# Code Callgraph HTML

> 把源代码变成一张**可点击、可缩放、单文件**的函数调用图文档。

![调用图预览](docs/graph-preview.png)

点任意函数节点，右侧抽屉展开它的实现说明；图与抽屉之间有可拖分隔条，图区可滚轮缩放、拖动平移。

---

## 这是什么

给一份代码，生成一个**零依赖的单文件 HTML**：

- **上半场是图**：从入口函数（`main`）开始的有向调用图，箭头 = 调用方向，边上标调用行号；
- **下半场是文档**：每个函数一个抽屉，含职责、在流程中的位置、输入输出、逐段实现步骤、真实源码、伪代码、参数表、设计取舍、易错点、上下游、外部依赖、异常边界。

适合：接手陌生代码、做 Code Review、写技术方案、给新人做代码导览。

## 特性

- **点击即看实现**：节点 → 抽屉，13 类字段，字段块可折叠
- **步骤直接带代码**：每个实现步骤下方自动贴出对应源码片段（≤18 行默认展开，更长折叠）
- **步骤说明有硬标准**：每步 ≥60 字符，写清动作 / 动机 / 参数 / 边界，`check_steps.py` 可校验
- **源码直出**：抽屉里显示该函数的真实源码片段（带行号、注释灰化），不用另开文件
- **多文件**：一个文档可以横跨多个源文件，每个函数用 `file` 指定自己的文件
- **上下游可跳转**：抽屉里的函数名可点击，沿调用链连续浏览
- **图可缩放/平移**：滚轮以鼠标为中心缩放，空白处拖动平移，一键“适应窗口”
- **分隔条可拖动**：图与抽屉之间的宽度可调，并写入 `localStorage` 记忆
- **自动布局**：不写坐标也能排；宽层自动切横向（左→右），否则纵向（上→下），贝塞尔曲线连接
- **模块筛选**：函数带 `module` 时出现模块按钮，一键隐藏整个模块——几百个函数的项目靠它分批看
- **二维／三维切换**：三维图按调用层叠放，每层随函数数扩展。拖动旋转，滚轮以鼠标为中心缩放，Shift + 拖动平移。选中函数可聚焦上下游，点连线可看调用行号。跨层直调、共享依赖和递归边沿用 spec 中的实际端点。
- **浅色／深色切换**：默认跟随系统。顶部按钮可切换浅色和黑色系深色，浏览器支持本地存储时会记住所选主题。
- **动态图例**：只显示实际用到的配色类别，名称中性（入口/主流程/收尾/工具/回调）
- **单文件、零依赖**：无 CDN、无外部字体，离线可开，可直接发给别人
- **搜索过滤**：顶部搜索框按名称 / 作用过滤并变暗不匹配节点

## 快速开始

需要 Python 3.8+，无第三方依赖。

```bash
git clone <this-repo> code-callgraph-html
cd code-callgraph-html

python scripts/render_html.py examples/minimal/spec.json examples/minimal/demo_callgraph.html
```

打开 `examples/minimal/demo_callgraph.html` 即可。示例源码只有 4 个函数，spec 里**没有写坐标**，布局由渲染器自动计算。

## spec.json 格式

`spec.json` 是你唯一要手写的东西：描述函数、行号、调用边。

```json
{
  "title": "demo.py — 函数调用关系与实现说明",
  "source_file": "demo.py",
  "stats": {"functions": 4, "edges": 3, "call_sites": 3, "unreachable": 0},
  "functions": [
    {
      "id": "main", "name": "main", "sig": "main()",
      "start": 1, "end": 4, "kind": "entry",
      "short": "入口，串起三个步骤",
      "role": "程序入口：依次调用 load / clean / save。",
      "io": "输入：无<br>输出：无",
      "where": "位于调用链最顶层。",
      "steps": [{"t": "读取数据", "l": "L2", "d": "data = load()"}],
      "pseudocode": "data = load()",
      "params": [],
      "tradeoffs": "入口只做编排。",
      "gotchas": ["任一子步骤抛错都会中断后续步骤。"],
      "up": [], "down": ["load", "clean", "save"],
      "external": "无", "exc": "透传子函数异常。"
    }
  ],
  "edges": [
    {"s": "main", "t": "load", "l": "L2"}
  ]
}
```

### 顶层字段

| 字段 | 必填 | 说明 |
|---|---|---|
| `title` | ✅ | 页面标题 |
| `source_file` | ✅ | 源码路径；相对路径按 **spec 所在目录** 解析 |
| `view` | ❌ | 起始视图，`"2d"` 或 `"3d"`。省略时，函数数大于 40 或调用深度大于 4 自动打开三维 |
| `stats` | ❌ | 顶部统计：`functions` / `edges` / `call_sites` / `unreachable` |
| `scope` | ❌ | 覆盖范围声明（如「仅 main 第一层调用链，15 / 约 800 函数」），显示在统计后；只分析部分代码时必须填 |
| `functions` | ✅ | 函数列表，见下 |
| `edges` | ✅ | 调用边 `{s, t, l, dashed}` |
| `layout` | ❌ | 手写坐标 `{id: [x, y, w, h]}`；省略则自动分层 |
| `dir` | ❌ | 仅配合手写 `layout`：`h`（横向）/ `v`（纵向） |
| `viewbox` | ❌ | `[x, y, w, h]`，**必须 4 个数**；否则自动计算 |

### functions[] 字段

| 字段 | 说明 |
|---|---|
| `id` / `name` | 唯一 id / 显示名 |
| `sig` | 完整签名，显示在抽屉标题 |
| `file` | 该函数所在文件（相对 spec 目录）；跨文件项目用它，不填则继承 `source_file` |
| `module` | 模块名（如 `cmdline` / `eal`）。模块数 > 1 时前端出现模块筛选按钮；大项目建议必填 |
| `start` / `end` | 源码起止行（含），用于截取源码 |
| `kind` | 配色分类：`entry` / `train` / `eval` / `util` / `cb`（未知值回退为 `util`） |
| `short` | 图上一句话作用 |
| `role` / `io` / `where` | 职责、输入输出副作用、在流程中的位置 |
| `steps` | `[{t, l, d}]`：步骤标题、**行号**、说明；`l` 支持 `L2` / `L10-18` / `L10,18`，渲染器会自动贴出对应代码 |
| `pseudocode` | 核心流程伪代码（可空） |
| `params` | `[[参数, 取值, 说明]]` |
| `tradeoffs` / `gotchas` | 设计取舍、易错点 |
| `up` / `down` | 上下游函数 id 列表，抽屉里可点击 |
| `external` / `exc` | 外部依赖、异常与边界 |

> `kind` 只决定节点配色，不代表语义限制。

## 自动布局

省略 `layout` 时：

1. 按调用边做**最长路径分层**（回调边计层、自环不计）；
2. **横向布局**：层 = 列，入口在左列正中，所有列垂直居中于同一中轴；
3. **列数由节点数动态解出**，没有硬编码上限：`cols = round(sqrt(目标长宽比 × N × 行高 / 列宽))`，并保证每列至少 6 个——N=6→1 列、13→2 列（7+6）、23→3 列、40→4 列；
4. 多列按行填充，行与行对齐；
5. 出边多的节点自动增高，给边锚点留出空间；
6. 边锚点沿节点边缘分散、按目标位置排序、初段朝目标倾斜（减少交叉）；
7. 连线一律三次贝塞尔曲线，标签放在靠近目标端（t≈0.74）；
8. 按内容边界 + padding 自动生成 `viewBox`。

实测 18 层深链也能正常生成，靠缩放/平移浏览。需要精细排版时再手写 `layout` + `dir` 覆盖。

## 作为 DSH Skill 使用

本仓库同时是一个 [DSH](https://github.com/deepseek-ai) Skill：

```bash
cp -r . ~/.dsh/skills/code-callgraph-html
```

Windows PowerShell：

```powershell
Copy-Item -Recurse . "$env:USERPROFILE\.dsh\skills\code-callgraph-html"
```

之后在会话里说“用 code-callgraph-html 分析这份代码”即可。`SKILL.md` 是给 agent 的指令：调用边判定口径、文档密度标准、交互规范、反模式。

## 校验

三个层次，建议全跑：

```bash
# 1) 渲染（会校验边端点、行号范围）
python scripts/render_html.py spec.json out.html

# 2) 步骤详细度（每步 ≥60 字符，推荐 80+）
python scripts/check_steps.py spec.json
#   steps=78 below_min(60)=0 below_rec(80)=18

# 3) 运行时冒烟（用最小 DOM 桩真执行内联脚本）
node scripts/smoke_test.js out.html
#   SMOKE OK  functions=15
```

冒烟测试能抓 `node --check` 查不出的错误：TDZ（`let` 在声明前被访问）、未定义变量、初始化期异常——这类问题会让脚本中断、**节点点不开**。

渲染器会直接拒绝：

- 边的 `s` / `t` 指向不存在的函数；
- `start` / `end` 超出源码行数或顺序颠倒；
- `viewbox` 不是 4 个数字（回退为自动计算，不报错）。

成功时输出 `ok functions=11 edges=15 layout=manual bytes=55676`，`layout` 为 `manual` 或 `auto`。

## 项目结构

```
.
├── SKILL.md                  # DSH skill 指令（调用边口径、密度标准、交互规范）
├── scripts/
│   ├── render_html.py        # 渲染器
│   ├── graph_3d.js           # 渲染时嵌入的三维视图
│   ├── check_steps.py        # 步骤详细度检查
│   └── smoke_test.js         # 生成物运行时冒烟测试
├── examples/
│   ├── minimal/              # 最小可运行示例（4 函数）
│   │   ├── demo.py
│   │   ├── spec.json
│   │   └── demo_callgraph.html
│   └── full/                 # 完整示例（11 函数，跨分支/循环/回调）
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
