# Code Callgraph HTML

> 把源代码变成一张**可点击、可缩放、单文件**的函数调用图文档。

![三维调用图预览，深色模式下选中 train 函数并展开源码抽屉](docs/graph-preview.png)

可在二维与三维之间切换。点函数节点打开右侧说明抽屉，拖动分隔条可以调整抽屉宽度。

---

## 这是什么

给一份代码，生成一个**零依赖的单文件 HTML**：

- **调用图**展示入口、调用者和被调用者。二维图在边上标调用行号，三维图可点边查看行号。
- **函数抽屉**展示职责、流程位置、输入输出、**完整入参、变量词典、非节点函数括号释义**、实现步骤、源码、伪代码、设计取舍、易错点、上下游、外部依赖和异常边界。

适合：接手陌生代码、做 Code Review、写技术方案、给新人做代码导览。

## 特性

- **点击即看实现**：节点 → 抽屉，字段块可折叠；默认只展示「阅读流程」页，巨额变量词典不参与流程排版
- **入参说清楚**：每个函数逐项列出 `name/type/default/meaning/notes`；CLI 选项、`args.xxx` 字段、环境变量和闭包输入也写出来源、默认值、单位与约束
- **变量不猜名、另放一页**：每个函数附带 `variables` 词典，解释形参、局部/循环/推导式变量、闭包自由变量、模块全局导入和全局函数别名；Python 源由 AST 对账名称覆盖。变量词典是抽屉里的独立页签「变量词典 N」，默认隐藏，流程页保持紧凑
- **变量可点、可回退、看得见**：正文、入参和释义中的变量引用用虚线下划线标出；点击后自动切到变量页并滚动到对应卡片。来源引用立即变成实心橙底反色字并保留外圈，目标卡片用浅橙背景、橙色粗边和“当前选中”徽标持续标记（深色主题有专用配色）。顶部粘性「← 返回刚才位置」恢复原页签、滚动位置与焦点；支持连续跳转、逐级返回和键盘 Enter/Space
- **函数名后紧跟括号**：说明中提到的 helper、标准库、第三方 API 等非节点函数必须在首次出现处显示 `函数名（详细作用）`，并在当前抽屉集中列出；不再只看到 `dist.all_reduce` 或 `single.batch` 这种裸名字
- **步骤直接带代码**：每个实现步骤下方自动贴出对应源码片段（≤18 行默认展开，更长折叠）
- **步骤说明可对照源码**：按照关键行为和分支拆解步骤。`check_steps.py` 标记值得复核的短项，准确性和覆盖范围按源码检查
- **源码直出**：抽屉里显示该函数的真实源码片段（带行号、注释灰化），不用另开文件
- **多文件**：一个文档可以横跨多个源文件，每个函数用 `file` 指定自己的文件
- **上下游可跳转**：抽屉里的函数名可点击，沿调用链连续浏览
- **二维图**：滚轮以鼠标为中心缩放，拖动空白平移；「主干」回到入口附近，「全图」恢复完整视野
- **分隔条可拖动**：图与抽屉之间的宽度可调，并写入 `localStorage` 记忆
- **自动布局**：二维图按调用层从左向右布局，三维图按调用层从上到下叠放
- **模块筛选**：多个模块可以分别显示或隐藏，二维和三维共用筛选状态
- **三维图**：拖动旋转，滚轮以鼠标为中心缩放，Shift + 拖动平移，「适应窗口」复位。选中后只标注当前函数及其直接上下游。悬停可加粗标签，隐藏或截断的名称会临时完整显示。点击相连的函数名可跳转，橙色虚线标记跨层直调。
- **三维工具栏**：用「显示网格」开关分层辅助线，默认关闭。「定位函数」支持不区分大小写的模糊匹配，字符按顺序出现即可。结果先按层号、再按同层函数名排序，可点击或用方向键和 Enter 选择。
- **浅色／深色切换**：默认跟随系统。顶部按钮可切换浅色和黑色系深色，浏览器支持本地存储时会记住所选主题。
- **动态图例**：只显示实际用到的配色类别，名称中性（入口/主流程/收尾/工具/回调）
- **单文件、零依赖**：无 CDN、无外部字体，离线可开，可直接发给别人
- **搜索过滤**：顶部搜索框按函数名和说明筛选，二维图淡化不匹配节点，三维图隐藏不匹配节点

## 快速开始

需要 Python 3.8+，无第三方依赖。

```bash
git clone https://github.com/zhangxiaoshuang0701/code-callgraph-html.git
cd code-callgraph-html

python scripts/render_html.py examples/minimal/spec.json examples/minimal/demo_callgraph.html
```

用浏览器打开示例 HTML 即可离线查看。

| 示例 | 打开时的视图 |
|---|---|
| [最小示例](examples/minimal/demo_callgraph.html) | 4 个函数，默认二维 |
| [完整示例](examples/full/experiment_callgraph.html) | 11 个函数，默认三维，可切回二维 |

## spec.json 格式

`spec.json` 是你唯一要手写的东西：描述函数、行号、调用边。

```json
{
  "title": "demo.py — 函数调用关系与实现说明",
  "source_file": "demo.py",
  "schema_version": 2,
  "stats": {"functions": 4, "edges": 3, "call_sites": 3, "unreachable": 0},
  "functions": [
    {
      "id": "main", "name": "main", "sig": "main()",
      "start": 1, "end": 4, "kind": "entry",
      "short": "入口，串起三个步骤",
      "role": "程序入口：依次调用 load / clean / save 三个本图节点，由 save 通过 [[fn:print]] 输出结果。",
      "io": "输入：无<br>输出：无",
      "where": "位于调用链最顶层。",
      "steps": [{"t": "读取数据", "l": "L2", "d": "调用 load 得到 [[var:data]]，供后续清洗使用。"}],
      "pseudocode": "data = load()",
      "params": [],
      "variables": [
        {"name": "data", "scope": "局部变量", "type": "list", "meaning": "load 返回的原始数据，传给 clean 前的输入"},
        {"name": "cleaned", "scope": "局部变量", "type": "list", "meaning": "clean 过滤后的新列表，传给 save 输出"}
      ],
      "tradeoffs": "入口只做编排。",
      "gotchas": ["任一子步骤抛错都会中断后续步骤。"],
      "up": [], "down": ["load", "clean", "save"],
      "external": "无", "exc": "透传子函数异常。"
    }
  ],
  "edges": [
    {"s": "main", "t": "load", "l": "L2"}
  ],
  "non_node_functions": [
    {"key": "print", "label": "print(items)", "role": "Python 内置输出函数：把 items 转成字符串写到 stdout 并追加换行，返回 None；本示例只有这一处 I/O 副作用。", "match": ["print("]}
  ]
}
```

这只是 `main` 的节选，完整且通过 `audit_spec.py` 的 v2 示例见 [`examples/minimal/spec.json`](examples/minimal/spec.json)。入参的每个对象要给出五个非空字段，例如：

```json
{"name": "items", "type": "可迭代对象", "default": "必填，由 main 传入 data", "meaning": "待过滤的数据序列", "notes": "元素必须能与整数 1 比较；函数不修改 items，返回新列表"}
```

### 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `title` | ✅ | 页面标题 |
| `schema_version` | v2必填 | 填写 `2` 启用完整入参、变量词典和非节点函数释义契约；旧文件省略时按 v1 兼容渲染 |
| `source_file` | ✅ | 源码路径；相对路径按 **spec 所在目录** 解析 |
| `view` | ❌ | 起始视图，`"2d"` 或 `"3d"`。省略时，函数数大于 40 或调用深度大于 4 自动打开三维 |
| `stats` | ❌ | 顶部统计：`functions` / `edges` / `call_sites` / `unreachable` |
| `scope` | ❌ | 覆盖范围声明（如「仅 main 第一层调用链，15 / 约 800 函数」），显示在统计后；只分析部分代码时必须填 |
| `functions` | ✅ | 函数列表，见下 |
| `non_node_functions` | v2必填 | 说明文字引用的非节点函数字典：`{key,label,role,match?}`，见下 |
| `edges` | ✅ | 调用边 `{s, t, l, dashed}` |
| `layout` | ❌ | 二维图的手写坐标 `{id: [x, y, w, h]}`；省略则自动分层 |
| `dir` | ❌ | 仅配合手写 `layout`：`h`（横向）/ `v`（纵向） |
| `viewbox` | ❌ | `[x, y, w, h]`，**必须 4 个数**；否则自动计算 |

### functions[] 字段

| 字段 | 说明 |
|---|---|
| `id` / `name` | 唯一 id / 显示名 |
| `sig` | 完整签名，显示在抽屉标题 |
| `file` | 该函数所在文件（相对 spec 目录）；跨文件项目用它，不填则继承 `source_file` |
| `module` | 模块名（如 `cmdline` / `eal`）。模块数 > 1 时前端出现模块筛选按钮 |
| `start` / `end` | 源码起止行（含），用于截取源码 |
| `kind` | 配色分类：`entry` / `train` / `eval` / `util` / `cb`（未知值回退为 `util`） |
| `short` | 图上一句话作用 |
| `role` / `io` / `where` | 职责、输入输出副作用、在流程中的位置。正文可用 `[[fn:key]]`，也可以用 `<code>func(...)</code>` 让渲染器按 `match` 自动识别 |
| `steps` | `[{t, l, d}]`：步骤标题、**行号**、说明；`l` 支持 `L2` / `L10-18` / `L10,18`，渲染器会自动贴出对应代码 |
| `pseudocode` | 核心流程伪代码（可空） |
| `params` | v2：`{name,type,default,meaning,notes}` 对象数组；旧版三列数组仅兼容，审计不通过 |
| `variables` | v2：`{name,scope,type,meaning}` 数组，完整变量词典；Python 源会按 AST 对账缺失名称。名称是 `[[var:name]]` 的目标 |
| `tradeoffs` / `gotchas` | 设计取舍、易错点 |
| `up` / `down` | 上下游函数 id 列表，抽屉里可点击 |
| `external` / `exc` | 外部依赖、异常与边界 |

> `kind` 只决定节点配色，不代表语义限制。

### v2 详细度示例：变量引用与返回

在说明文字里写 `[[var:data]]`，渲染为可点击的 `data`；点击后从「阅读流程」切到「变量词典」页并滚动到 `data` 卡片，不改变图区缩放。来源引用用高对比实心橙色标明，目标卡片用浅橙底、橙粗边和“当前选中”徽标持续定位。抽屉顶部会出现「← 返回刚才位置」，返回时恢复点击前的页签、抽屉滚动位置和焦点。连续点多个变量会按栈记录，返回按钮逐级恢复；切换函数或手动点页签时清空历史。`[[var:...]]` 必须对应当前函数 `variables[].name`，未知名称会使渲染失败；裸的 `<code>data</code>` 在整段内容恰好是变量名时也会自动成为变量引用。

### v2 详细度示例：非节点函数

`non_node_functions` 放“说明里提到、但没有作为节点出现在 `functions[]`”的函数/方法/构造器。`role` 要说清行为、输入返回、副作用和失败边界；`match` 是正文 `<code>` 片段里用来识别它的子串。

```json
{
  "key": "single.batch",
  "label": "single.batch(examples, pad_id)",
  "role": "同目录单卡模块的组批函数：把样本补到最长序列并按 8 的倍数对齐，生成 NPU 上的 input_ids、labels、attention_mask 三个二维张量；填充位置不计损失。",
  "match": ["single.batch"]
}
```

正文写 `[[fn:single.batch]]` 后渲染为 `single.batch（上述作用）`；同一抽屉后续再提只显示函数名。`gotchas`、`params`、`variables[].meaning` 等会转义的文本必须用令牌，不能依赖 `<code>` 自动识别。渲染器会拒绝未知令牌，并在抽屉底部汇总当前用到的完整释义。

## 自动布局

渲染器把循环调用的函数放在同一层，再按最长调用路径划分层级。跨层直调、回调和自递归都保留实际的调用边。

- **二维**按模块分带，层级从左到右排列。宽层按节点数拆成多列，贝塞尔曲线连接节点。可用 `layout` 和 `dir` 覆盖自动布局。
- **三维**从上到下叠放调用层。每层的面积随节点数扩展，层内网格间距保持固定。旋转、平移和缩放可以从不同角度查看调用。

## 作为 Skill 使用

在 Codex 中安装本仓库后，可输入「用 `$code-callgraph-html` 分析这份代码」。`SKILL.md` 定义了调用边的记录口径和生成流程。

也可以将仓库复制到 DSH 的技能目录。

```bash
cp -r . ~/.dsh/skills/code-callgraph-html
```

Windows PowerShell：

```powershell
Copy-Item -Recurse . "$env:USERPROFILE\.dsh\skills\code-callgraph-html"
```

## 校验

三个层次，建议全跑：

```bash
# 1) 审计 v2 详细度（入参五字段、变量词典、AST 名称覆盖、非节点函数字典）
python scripts/audit_spec.py spec.json

# 2) 渲染（会校验边端点、行号范围、正文函数令牌）
python scripts/render_html.py spec.json out.html

# 3) 标记需要复核的短步骤（低于 60 字符时返回非零）
python scripts/check_steps.py spec.json
#   steps=78 below_min(60)=0 below_rec(80)=18

# 4) 运行时冒烟（用最小 DOM 桩真执行内联脚本）
node scripts/smoke_test.js out.html
#   SMOKE OK  functions=15
```

冒烟测试执行生成页的内联脚本，检查视图和主题切换、旋转缩放、点击标签、源码抽屉，以及 v2 的入参卡片、变量词典、非节点函数释义和令牌替换；还会模拟点击变量/键盘点击，验证阅读页→变量页的切换、`aria-selected`/`aria-current`、来源和目标两套选中标记、滚动定位，以及「返回刚才位置」恢复原页签/滚动位置和返回栈。

渲染器会直接拒绝：

- 边的 `s` / `t` 指向不存在的函数；
- `non_node_functions` 的 key 重复、正文 `[[fn:...]]` 指向未注册 key、`[[var:...]]` 指向本函数不存在的变量，或字典条目从未被引用；
- `start` / `end` 超出源码行数或顺序颠倒；
- 函数列表为空、函数 ID 重复，或 `view` 取值无效。

`viewbox` 缺失或格式不合要求时，渲染器会按二维图的范围自动计算。成功日志包含函数数、调用边数、布局方式、起始视图和 HTML 字节数。

## 项目结构

```
.
├── SKILL.md                  # 技能指令
├── scripts/
│   ├── render_html.py        # 渲染器
│   ├── graph_3d.js           # 渲染时嵌入的三维视图
│   ├── audit_spec.py         # v2 详细度与 Python 变量名称覆盖审计
│   ├── check_steps.py        # 步骤详细度检查
│   └── smoke_test.js         # 生成物运行时冒烟测试
├── examples/
│   ├── minimal/              # 带 v2 入参、变量与非节点函数示例（4 函数）
│   │   ├── demo.py
│   │   ├── spec.json
│   │   └── demo_callgraph.html
│   └── full/                 # 旧版完整示例（11 函数，跨分支/循环/回调，兼容 v1）
│       ├── experiment.py
│       ├── spec.json
│       └── experiment_callgraph.html
└── docs/graph-preview.png
```

## 已知限制

- 分层布局是**近似**，不追求最少交叉；多父节点天然会有交叉，靠悬停高亮缓解。
- 深图（>6 层）纵向很长，依赖缩放/平移，不保证一屏看完。
- 动态调用（`getattr` / `eval` / 反射）无法自动识别，需在 spec 里手动补边并标 `?`。
- 界面为中文。
- 不生成 `.drawio`；如需可编辑的图，请用本项目产物截图或自行转换。

## License

[MIT](LICENSE)
