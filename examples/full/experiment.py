"""Single-NPU, answer-only supervised LoRA training and independent evaluation."""
# 阅读顺序建议：main（入口）→ train（训练主流程）→ encode/batch（数据处理）
# → validation_loss（选择权重）→ evaluate（加载权重并生成回答）。
# 这是使用 LoRA 进行 SFT 的单卡实验：正确回答提供监督信号，LoRA 决定更新哪些参数。
# 示例（在已配置好的服务器容器 /workspace 内执行）：
#   /workspace/venv/bin/python experiment.py train --output runs/new-run
#   /workspace/venv/bin/python experiment.py evaluate --adapter runs/main/adapter --output results/check.json
import argparse
import json
import math
import random
import time
from pathlib import Path

import torch
# 注册昇腾 NPU 后端，让 PyTorch 支持 npu 设备；即使下文不直接引用该模块也需要导入。
import torch_npu
from peft import LoraConfig, PeftModel, get_peft_model
from transformers import AutoModelForCausalLM, AutoTokenizer, set_seed

# 数据路径相对于脚本所在目录确定，因此从其他工作目录启动也能找到 data/。
ROOT = Path(__file__).resolve().parent
# 本实验固定使用容器内第 0 张昇腾卡；容器仅映射了宿主机第 0 张计算卡。
DEVICE = 'npu:0'
# 评测允许的类别集合，必须与 prepare_data.py 中的标注规则保持一致。
CATEGORIES = {'退款', '物流', '产品咨询', '其他'}

# 保存配置或结果；ensure_ascii=False 保留可读的中文，indent=2 方便人工检查。
def save_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2))

# 读取 data/train.jsonl、validation.jsonl 或 test.jsonl；JSONL 每行是一条完整样本。
# 每条样本包含 id、messages，最后一条 message 是标准 assistant 回答。
def rows(split):
    return [json.loads(line) for line in (ROOT / 'data' / f'{split}.jsonl').read_text().splitlines()]

# 加载本地分词器和基座模型。训练、基座评测、适配器评测都会从这里开始。
def load(model_path):
    # 固定 Python / NumPy / PyTorch 等随机种子，尽量提高可复现性；不保证跨环境逐位一致。
    set_seed(42)
    # 设备不可用就报错，避免意外改用 CPU 继续执行。
    assert torch.npu.is_available(), 'Ascend NPU unavailable'
    torch.npu.set_device(DEVICE)
    # 只使用指定目录中的模型文件，禁止自动联网下载。分词器把文本映射为 token ID。
    tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True)
    # 借用结束符作为填充值；后面必须通过 attention_mask 和 labels 遮罩区分真实结束符与填充。
    tokenizer.pad_token = tokenizer.eos_token
    # BF16 加载基座，降低存储和计算成本；这是浮点精度设置，不是 4-bit 量化。
    # eager 使用常规注意力实现，便于这次小模型实验在昇腾环境运行。
    model = AutoModelForCausalLM.from_pretrained(
        model_path, torch_dtype=torch.bfloat16, attn_implementation='eager', local_files_only=True)
    # 把模型放到 NPU；输入张量也必须放到同一设备。
    model.to(DEVICE)
    return model, tokenizer

# 用模型自带的聊天模板加入角色/消息边界，不能只把 system 和 user 文本随意拼接。
# add_generation_prompt=True 添加助手开始回答的提示；关闭思考模板以直接生成 JSON。
def prompt(tokenizer, messages):
    return tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True,
                                          enable_thinking=False)

# 把一条完整对话变成监督训练样本：输入包含提示和正确答案，损失只覆盖答案。
def encode(tokenizer, row):
    messages = row['messages']
    # 去掉最后的标准答案，把其余消息转成“等待助手回答”的前缀；模板已有特殊标记。
    prefix = tokenizer.encode(prompt(tokenizer, messages[:-1]), add_special_tokens=False)
    # 答案末尾加 eos，让模型同时学会何时结束回答。
    answer = tokenizer.encode(messages[-1]['content'] + tokenizer.eos_token, add_special_tokens=False)
    # 本实验序列上限为 256 token；超长直接报错，避免静默截断答案导致错误监督。
    assert len(prefix) + len(answer) <= 256, 'Increase documented sequence limit; never truncate answers'
    # input_ids 是完整输入；labels 中 -100 表示忽略该位置的损失。
    # 模型内部会进行 next-token 对齐（shift），调用方无需手工将 labels 左移。
    # 提示仍参与上下文计算，只是不要求模型学习复述提示。
    return {'input_ids': prefix+answer, 'labels': [-100]*len(prefix)+answer}

# 将不同长度的样本右侧补齐，组成 [batch_size, sequence_length] 的二维张量。
def batch(examples, pad_id):
    # 取本批次最长序列，再向上对齐到 8 的倍数；减少填充并保持规整尺寸。
    length = math.ceil(max(len(e['input_ids']) for e in examples)/8)*8
    # 下面的三分支分别处理：
    # input_ids：用 pad_id 补齐；labels：用 -100 补齐，填充不计入损失；
    # attention_mask：真实 token 为 1，填充为 0，防止注意力使用填充内容。
    # 这里的 attention_mask 与模型内部防止看到未来 token 的因果遮罩作用不同。
    return {key: torch.tensor([
        (e['input_ids']+[pad_id]*(length-len(e['input_ids']))) if key == 'input_ids'
        else (e['labels']+[-100]*(length-len(e['labels']))) if key == 'labels'
        else ([1]*len(e['input_ids'])+[0]*(length-len(e['input_ids'])))
        for e in examples], device=DEVICE) for key in ['input_ids', 'labels', 'attention_mask']}

@torch.inference_mode()
# 验证时只做前向计算，不更新参数；上面的 inference_mode 也禁用了梯度记录。
def validation_loss(model, dataset, pad_id):
    # 切换为评估模式，关闭 dropout 等训练专用随机行为；这本身不等于关闭梯度。
    model.eval()
    total = count = 0
    for start in range(0, len(dataset), 4):
        inputs = batch(dataset[start:start+4], pad_id)
        # 因果语言模型使用 logits[:, :-1] 预测 labels[:, 1:]；统计真正参与损失的答案 token。
        tokens = (inputs['labels'][:, 1:] != -100).sum().item()
        # 模型 loss 是本批有效 token 的平均损失；乘回 token 数后累加，最后算全验证集平均。
        # 这样避免不同批次答案长度不同时，简单平均批次 loss 带来的权重偏差。
        total += model(**inputs).loss.float().item()*tokens
        count += tokens
    return total/count

# 训练主流程：准备 LoRA → 编码数据 → 梯度更新 → 验证 → 保存适配器。
def train(args):
    output = Path(args.output)
    # 输出目录必须不存在，防止重复运行覆盖已有训练成果；请为新实验指定新目录。
    output.mkdir(parents=True, exist_ok=False)
    model, tokenizer = load(args.model)
    # 训练不需要自回归推理的 KV cache，关闭它以减少无用缓存。
    model.config.use_cache = False
    # PEFT 冻结基座并在目标层加入 LoRA：有效权重 W + (alpha/r)·B·A。
    # r=8 决定低秩中间维度；alpha=16，所以缩放系数为 2；dropout=0.05 仅作用于 LoRA 分支。
    # 本模型共 28 层，每层 q_proj、v_proj 各一对 A/B，总共 56 对、112 个小矩阵。
    # q_proj 的 A=[8,1024]、B=[2048,8]；v_proj 的 A=[8,1024]、B=[1024,8]。
    # PEFT 默认会将这里的可训练 LoRA 浮点参数提升为 FP32，基座保持 BF16。
    model = get_peft_model(model, LoraConfig(task_type='CAUSAL_LM', r=8, lora_alpha=16,
                           lora_dropout=0.05, target_modules=['q_proj', 'v_proj']))
    model.print_trainable_parameters()
    # 仅将 requires_grad=True 的参数交给优化器，本配置中就是新增的 LoRA 参数。
    trainable = [p for p in model.parameters() if p.requires_grad]
    # 训练集用于梯度更新；验证集只用于计算损失和选权重，训练过程不读取测试集。
    data = [encode(tokenizer, r) for r in rows('train')]
    valid = [encode(tokenizer, r) for r in rows('validation')]
    pad = tokenizer.pad_token_id
    # 先记录尚未训练时的验证损失，作为对照。LoRA 默认初始化使修正分支起初为零。
    initial = validation_loss(model, valid, pad)
    # AdamW 根据梯度及其历史统计更新参数；weight_decay 提供权重衰减。
    optimizer = torch.optim.AdamW(trainable, lr=args.lr, weight_decay=0.01)
    # 一次 step 指优化器更新一次，不是处理一个小批次。
    # 本次 200 条 / batch=4 = 50 小批次；每累积 2 批更新一次，得到 25 step/轮。
    per_epoch = math.ceil(math.ceil(len(data)/args.batch_size)/args.accumulation)
    # 默认 3 轮共 75 step；max_steps 非零时用于限制更新次数，方便两步试跑。
    steps = min(args.max_steps, per_epoch*args.epochs) if args.max_steps else per_epoch*args.epochs
    # 前约 10% 的更新逐渐提高学习率；剩余更新线性衰减。小试跑至少预热 1 步。
    warmup = max(1, int(steps*0.1))
    # LambdaLR 要求返回基础学习率的倍数；step 是调度器的步索引。
    def rate(step):
        return (step+1)/warmup if step < warmup else max(0.0, (steps-step)/max(1, steps-warmup))
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, rate)
    # 保存实际参数配置，方便复现实验；此处不保存优化器状态，因此不是断点续训检查点。
    config = dict(vars(args))
    config.update(train_examples=len(data), validation_examples=len(valid), optimizer_steps=steps,
                  trainable_parameters=sum(p.numel() for p in trainable),
                  total_parameters=sum(p.numel() for p in model.parameters()),
                  dtype='bfloat16 base / float32 LoRA', device=DEVICE, seed=42,
                  attention='eager', max_sequence_length=256, loss='assistant tokens only')
    save_json(output / 'training_config.json', config)
    print(json.dumps({'initial_validation_loss': initial, **config}, ensure_ascii=False), flush=True)
    history = []
    # 记录验证损失和最佳训练轮次；best_epoch=0 表示还没保存任何训练后的权重。
    best = initial
    best_epoch = 0
    step = 0
    # 计时从这里开始；不包含前面的模型加载、数据编码和初始验证。
    started = time.monotonic()
    # 清除参数梯度，设为 None 可以避免不必要的清零写入；首次更新前和每次更新后都要清理。
    optimizer.zero_grad(set_to_none=True)
    for epoch in range(1, args.epochs+1):
        # 每轮以固定但不同的种子打乱训练样本，避免每轮都按相同顺序学习。
        random.Random(42+epoch).shuffle(data)
        # 验证函数会切换到 eval，所以每轮训练开始时要切回 train，使 LoRA dropout 生效。
        model.train()
        losses = []
        batches = [data[i:i+args.batch_size] for i in range(0, len(data), args.batch_size)]
        # 把小批次分组实现梯度累积：默认 2 个 batch=4 的小批次，对应有效 batch=8。
        for start in range(0, len(batches), args.accumulation):
            group = batches[start:start+args.accumulation]
            for examples in group:
                # 一次前向计算得到答案 token 的交叉熵损失，原始基座也参与计算，但不更新其权重。
                loss = model(**batch(examples, pad)).loss
                # 发现 NaN 或无穷损失立即停止，避免继续写出无效权重。
                assert torch.isfinite(loss).item(), 'Non-finite loss'
                # 按本组实际批次数平均损失，再累积梯度；可处理最后一组批次数不足的情况。
                # 这里平均的是小批次的 token 平均损失，并非严格按整组答案 token 总数加权。
                # backward 只计算/累积梯度，真正修改参数要等 optimizer.step。
                (loss/len(group)).backward()
                losses.append(loss.item())
            # 在累积结束后将梯度总范数裁剪到 1.0；返回值 norm 是裁剪前的范数。
            norm = torch.nn.utils.clip_grad_norm_(trainable, 1.0).item()
            assert math.isfinite(norm) and norm > 0, 'Invalid or zero gradients'
            # 每个累积组只更新一次 LoRA 参数。
            optimizer.step()
            # 更新调度器，设置下一次优化器更新所使用的学习率。
            scheduler.step()
            optimizer.zero_grad(set_to_none=True)
            step += 1
            # 记录该累积组的平均训练 loss；lr 是调度后的值，即下一步学习率。
            event = {'step': step, 'epoch': epoch, 'loss': sum(losses[-len(group):])/len(group),
                     'grad_norm': norm, 'lr': scheduler.get_last_lr()[0],
                     'elapsed_seconds': round(time.monotonic()-started, 2)}
            history.append(event)
            print(json.dumps(event), flush=True)
            # 每次更新追加一行指标，即使后续训练失败，也保留已经完成的步骤记录。
            with (output/'train_metrics.jsonl').open('a') as stream:
                stream.write(json.dumps(event)+'\n')
            if step >= steps:
                break
        # 每个 epoch（或达到 max_steps 后的部分 epoch）结束，都在验证集上评估。
        current = validation_loss(model, valid, pad)
        print(json.dumps({'epoch':epoch, 'validation_loss':current}), flush=True)
        # 第一轮一定保存一份训练后适配器；之后只有验证损失改善才覆盖。
        # 因此这里选择“最佳已训练轮次”，不是在基座与所有轮次之间统一选优。
        if current < best or best_epoch == 0:
            best, best_epoch = current, epoch
            # 保存 A/B 适配器权重及其配置，不复制完整基座，也不将修正合并到原模型。
            model.save_pretrained(output/'adapter', safe_serialization=True)
            # 同时保存分词器与模板，使用适配器时仍需加载匹配的基座。
            tokenizer.save_pretrained(output/'adapter')
        # 保存训练摘要。peak_allocated_gib 是 PyTorch 跟踪的 NPU 已分配显存峰值，
        # 不等于 npu-smi 显示的整卡占用；elapsed_seconds 包含本循环中的验证和保存。
        save_json(output/'summary.json', {'initial_validation_loss':initial, 'best_validation_loss':best,
                  'best_epoch':best_epoch, 'completed_steps':step,
                  'last_training_loss':history[-1]['loss'],
                  'elapsed_seconds':round(time.monotonic()-started, 2),
                  'peak_allocated_gib':torch.npu.max_memory_allocated()/1024**3})
        if step >= steps:
            break
    # 最终检查权重文件存在；独立 evaluate 进程还会实际重新加载，验证文件可用。
    assert (output/'adapter'/'adapter_model.safetensors').is_file()

@torch.inference_mode()
# 基座评测、LoRA 评测与单条交互推理共用此函数；装饰器禁用梯度以降低推理成本。
def evaluate(args):
    model, tokenizer = load(args.model)
    # 不指定 adapter 就评测基座；指定后，在相同基座上挂载保存的 LoRA，推理时不训练。
    if args.adapter:
        model = PeftModel.from_pretrained(model, args.adapter, is_trainable=False)
    # 切换为评估模式，关闭 dropout 等训练专用随机行为；这本身不等于关闭梯度。
    model.eval()
    # 自回归生成时启用 KV cache，复用已生成前缀的键值，避免每个新 token 都重复算前缀。
    model.config.use_cache = True
    # 解码器模型做批量生成时左侧填充，让每条提示的最后一个位置都是有效 token。
    tokenizer.padding_side = 'left'
    test = rows('test')
    # 交互模式用用户问题替换测试集；空对象仅为复用样本结构，没有人工标准类别。
    if args.text:
        from prepare_data import SYSTEM
        test = [{'id':'interactive', 'messages':[{'role':'system','content':SYSTEM},
                 {'role':'user','content':args.text}, {'role':'assistant','content':'{}'}]}]
    predictions = []
    # 计时从这里开始；不包含前面的模型加载、数据编码和初始验证。
    started = time.monotonic()
    for start in range(0, len(test), args.batch_size):
        group = test[start:start+args.batch_size]
        # 只传入 system/user 及助手开始提示，绝不把标准答案作为生成输入。
        inputs = tokenizer([prompt(tokenizer, r['messages'][:-1]) for r in group],
                           return_tensors='pt', padding=True).to(DEVICE)
        # 贪心解码：每步选最高概率 token，不随机采样；最多生成 32 个新 token。
        generated = model.generate(**inputs, max_new_tokens=32, do_sample=False,
                  pad_token_id=tokenizer.pad_token_id, eos_token_id=tokenizer.eos_token_id)
        # generate 的返回包含输入前缀；按填充后的输入宽度切掉前缀，只解码新生成的回答。
        texts = tokenizer.batch_decode(generated[:, inputs['input_ids'].shape[1]:], skip_special_tokens=True)
        for row, text in zip(group, texts):
            # 严格解析完整回答，不剥离 Markdown 或额外解释，以便真实衡量 JSON 格式遵守情况。
            try:
                parsed = json.loads(text.strip())
                # 合规要求：必须为对象、只有 category 字段、且类别属于固定四类。
                valid = isinstance(parsed, dict) and set(parsed) == {'category'} and parsed['category'] in CATEGORIES
            except (ValueError, TypeError):
                parsed, valid = {}, False
            # 标准答案只在生成完成后用于评分；交互模式的标准类别为 None。
            expected = json.loads(row['messages'][-1]['content']).get('category')
            pred = {'id':row['id'], 'input':row['messages'][1]['content'], 'expected':expected,
                    'output':text, 'json_valid':valid,
                    'correct':(valid and parsed['category'] == expected) if expected is not None else None}
            predictions.append(pred)
            print(json.dumps(pred, ensure_ascii=False), flush=True)
    # 准确率要求格式合规且类别正确；JSON 合规率只看格式与取值范围。
    # 交互模式没有标准答案，所以 accuracy 为 None（写成 JSON 后显示 null）。
    result = {'model':args.model, 'adapter':args.adapter, 'split':'test' if not args.text else 'interactive',
              'count':len(predictions),
              'accuracy':None if args.text else sum(r['correct'] for r in predictions)/len(predictions),
              'json_compliance':sum(r['json_valid'] for r in predictions)/len(predictions),
              'generation':{'do_sample':False, 'max_new_tokens':32, 'enable_thinking':False},
              'elapsed_seconds':round(time.monotonic()-started, 2), 'predictions':predictions}
    save_json(args.output, result)
    print(json.dumps({k:v for k,v in result.items() if k != 'predictions'}, ensure_ascii=False), flush=True)

# 命令行入口；同一脚本通过 train/evaluate 子命令选择训练或推理评测。
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['train', 'evaluate'])
    # /model 是容器内基座模型的只读挂载路径，在其他环境运行时需显式修改。
    parser.add_argument('--model', default='/model')
    # train 时 output 是新建训练目录；evaluate 时 output 是结果 JSON 文件路径。
    parser.add_argument('--output', required=True)
    # 仅 evaluate 使用：适配器目录；省略表示只加载基座。
    parser.add_argument('--adapter')
    # 仅 evaluate 使用：提供单条问题以进入交互推理模式。
    parser.add_argument('--text')
    # 以下参数用于训练；batch-size 也控制评测时每批生成多少条。
    parser.add_argument('--epochs', type=int, default=3)
    # 0 表示按 epochs 完整训练；正数限制优化器更新次数，不会超过 epochs 的总步数。
    parser.add_argument('--max-steps', type=int, default=0)
    parser.add_argument('--batch-size', type=int, default=4)
    # 累计多少个小批次再更新一次；有效 batch 约为 batch-size × accumulation。
    parser.add_argument('--accumulation', type=int, default=2)
    parser.add_argument('--lr', type=float, default=3e-4)
    args = parser.parse_args()
    train(args) if args.command == 'train' else evaluate(args)

# 直接运行文件时执行入口；被其他 Python 文件导入时不自动开始训练。
if __name__ == '__main__':
    main()
