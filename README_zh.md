<p align="center"><img alt="Hermes Super Agent" src="assets/banner_zh.png"></p>

<p align="center">
<a href="https://github.com/JerryLiu369/hermes-super-agent/releases"><img alt="Release" src="https://img.shields.io/github/v/release/JerryLiu369/hermes-super-agent?style=flat-square&labelColor=17171B&color=C98516&label=release"></a>
<a href="https://github.com/JerryLiu369/hermes-super-agent/actions/workflows/ci.yml"><img alt="CI" src="https://img.shields.io/github/actions/workflow/status/JerryLiu369/hermes-super-agent/ci.yml?style=flat-square&labelColor=17171B&label=CI"></a>
<a href="https://hermes-agent.nousresearch.com/marketplace/super-agent"><img alt="Hermes plugin" src="https://img.shields.io/badge/Hermes-plugin-2F5DA8?style=flat-square&labelColor=17171B"></a>
<a href="https://www.python.org/"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-2F5DA8?style=flat-square&labelColor=17171B"></a>
<a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-2E7D4F?style=flat-square&labelColor=17171B"></a>
</p>

<p align="center"><a href="README.md">English</a> · 简体中文</p>

# Hermes Super Agent

**Hermes Super Agent（`super-agent`）** 是 [Hermes Agent](https://hermes-agent.nousresearch.com/marketplace/super-agent) 的插件，把聊天里的一个助手变成一支小团队：**助手**像一位靠谱的秘书，把耗时的慢活交给后台的**子代理**去跑，自己随时在线响应；每件活做完，结果都会先核实、确实转达给你，并记入账本留档。

插件专为在聊天软件里使用 Hermes 而写。它以纯 Python 钩子与 `tool_execution` 中间件直接运行在 Hermes 自身进程内——零额外模型调用、零外部守护进程或看门狗（watchdog），采用正向平台白名单（`governed_platforms`，默认 `["weixin"]`），并维护本地 SQLite 任务账本（`ledger.db`）。它从不直接往聊天窗口发消息；你看到的每一句回复，依然都出自助手。

![左边是聊天：助手把跑测试的活交给子代理，期间照常回答别的问题，最后汇报核实过的结果。右边是插件给子代理任务附上的背景材料，以及子代理交卷时助手收到的说明。](assets/demo_zh.gif)

两分钟看懂插件做了什么（中文配音，英文字幕）：

https://github.com/user-attachments/assets/cc78444b-8480-4d2d-a1bc-4a7651f855cc

## 安装

```bash
hermes plugins install JerryLiu369/hermes-super-agent/super-agent
hermes plugins enable super-agent
```

建议在 `~/.hermes/config.yaml` 中加上下面四项配置，改完后重启网关：

```yaml
delegation:
  gateway_mode: background          # 所有平台（包括微信）都把子代理放到后台跑
  max_iterations: 90                # 需要更多步数的子代理，多半已经卡住了
compression:
  in_place: true                    # Hermes 默认值：压缩时对话保留原来的会话 id
plugins:
  entries:
    super-agent:
      allow_gateway_injection: true # 允许插件唤醒助手，把被你新消息打断的汇报补上
```

最要紧的是 `delegation.gateway_mode: background`：在任何平台上，助手都先回你一句，结果跑完再单独发。Hermes 默认的 `auto` 下，一个平台等不等子代理取决于它的显示设置，微信默认是等的（见兼容性）。中途消息发不发（`display.interim_assistant_messages`）由你自己定，插件只要求 `gateway_mode`。`gateway_mode` 不是 `background` 时，启动自检会告诉助手一次。不开 `allow_gateway_injection` 也不影响日常使用，被你打断的汇报会等你发下一条消息时再一并补上。`compression.in_place: true` 本来就是 Hermes 的默认值，只要确认没被改成 `false` 就行：改成 `false` 后，每次压缩都会让对话换一个新的会话 id，插件会忘掉压缩前对这个对话知道的东西（见常见问题）。这项没开时，启动自检会告诉助手一次。如果安装时用了别的插件名，请把配置里的 `super-agent` 换成 `hermes plugins list` 显示的实际名称。

### 从 `proactive-agent` 升级

从 0.2.0 起，`hermes-proactive-agent` 改名为 Hermes Super Agent。功能不变，只是名字换了。

1. 按上面的命令安装并启用 `super-agent`，再停用旧插件：`hermes plugins disable proactive-agent`。
2. 把 `~/.hermes/config.yaml` 里的 `plugins.entries.proactive-agent` 改名为 `plugins.entries.super-agent`。
3. 想保留任务记录的话，首次启动前把 `<hermes home>/plugin-data/proactive-agent/ledger.db` 复制到 `<hermes home>/plugin-data/super-agent/ledger.db`。
4. 环境变量改用 `SUPER_AGENT_<配置名大写>`；旧的 `PROACTIVE_<配置名大写>` 仍然有效。

## 为什么要做这个

Hermes 本身就能把任务派给子代理在后台执行。但真正在聊天软件里用起来，常会遇到这六件糟心事：

- **聊天动不动冷场。** 助手自己跑起构建，或者一头扎进长链路排查，聊天窗口里十分钟没有半点回音。
- **子代理出发时两眼一抹黑。** 子代理看不到聊天记录也没有记忆，你交代过什么、之前试过什么、哪些东西千万不能碰，它一概不知。
- **卡住的子代理要么死循环，要么乱猜。** 同一个报错的命令翻来覆去地跑，直到把步数耗光；或者遇到不该由它拍板的分岔路口，自己随便猜一个往下走。
- **所谓“做完了”全凭自报。** 子代理说搞定了，助手就原话转告，没有证据也没有核验。
- **刚好赶上你发消息，结果就漏报了。** 后台结果刚送回来，你恰好发来一条新消息；助手只顾着回你这句话，刚才做完的任务就再没人提起。
- **任务一结束或网关一重启，前因后果全丢。** 子代理退场后，或者 Hermes 网关重启后，它刚才查到了什么、动过哪些文件，全都无从查起。

接下来的四节，按顺序说明插件如何逐一解决这些问题。

## 它做了什么

### 聊天始终保持响应

![一轮对话的时间轴：30 秒、60 秒、120 秒时助手各收到什么说明。](assets/promise-1_zh.png)

助手的每一轮对话都有时间预算：

- **满 60 秒时**，助手会收到一次提醒：在一两步之内先回复你，或者把剩下的慢活通过 `delegate_task` 派给子代理。
- **满 120 秒后**，当前这一轮暂停修改文件和执行命令。助手仍然可以读文件、看图（`vision_analyze`）、搜索、查网页（`web_search`、`web_extract`）、派发任务，或使用收尾工具：`memory`、技能类工具、`todo_list`、`clarify`，以及用 `process_manage` 查看（`list`）、轮询（`poll`）、读日志（`log`）或终止（`kill`）后台任务。
- **你在一轮中途发来新消息时**，计时立即归零重算，给助手留出处理新消息的时间。
- **上下文压缩不计时。** Hermes 在一轮中途压缩对话时，计时会暂停到摘要生成完毕，不会因为一次漫长的压缩就让助手直接进入 120 秒的暂停。万一某次压缩一直没报告结束，计时最多停 5 分钟。
- **等你的时间不计时。** Hermes 等你批准命令、回答 `clarify` 提问或输入密码时，计时同样暂停：这段时间花在你身上，不算助手的。

耗时命令同样不会拖住聊天。前台终端命令运行满 **30 秒**仍未结束时，插件会借助 Hermes 自带的让出机制（yield）将它转入后台（限 Hermes 的本地终端后端，只有它能把运行中的进程交给后台）：进程照常运行，结束时由 Hermes 通知助手，同时插件会明确告知助手“命令仍在后台运行，并非执行失败”。此外，插件会拒绝 `process_manage(action='wait')`，防止助手在原地干等后台任务而再次卡死聊天。

### 子代理出发前心里有数

![助手写的 delegate_task 交代，以及插件附在后面的背景材料。](assets/promise-2_zh.png)

子代理看不到聊天上下文，也没有记忆，全靠助手在派活时写好任务交代（`context`）。插件会在 `delegate_task` 发出前做一次把关；遇到下面两种情况，**每轮会退回一次**并说明原因：

- 任务交代不足 **120 个字符**，插件会提示助手补齐已知信息、具体目标路径或地址、禁止改动的部分、何时停手，以及怎样才算完成；
- 任务里点名要改某个文件，而另一个正在运行的子代理已经在改它，避免两个子代理互相覆盖。

同一轮里的第二次提交一律放行。凡是放行的任务，插件都会在助手写的交代后面自动附上一份背景材料：

- **你最近 6 条消息的原话**，像“别动 X”这类叮嘱能一字不差地传给子代理。
- **`USER.md` 和 `MEMORY.md`**，补上 Hermes 默认不给子代理加载的用户与环境记忆。这两个文件会原样整份附上，里面记着的关于你的信息（包括个人信息），受管的子代理都看得到。
- **当前正在运行的其他子代理**，以及它们正在修改的文件列表。
- **当前对话里最近未完成的任务记录**（查到了什么、卡在哪里、提过什么问题、收到过哪些 `steer` 纠正、改过哪些文件、完整日志路径在哪），让接手的子代理直接接着往下做，不必从头再探一遍路。
- **几条做事规矩**：只做分内的事；交代里已经查明的事直接拿来用，别从头再摸一遍，几项简单的只读检查合成一条命令；同样的错连犯两次就停；遇到不该自己定的事带回来问，不瞎猜；命令被拦截时不绕路硬闯；高风险改动必须留有回滚路径；不碰别的子代理正在改的文件；报完成之前先核实真实状态。
- **回报方式**：最后交一个 JSON 对象，包含 `status`（`completed`、`partial`、`blocked`、`needs_decision` 或 `failed`）、`summary`、`evidence` 和 `blockers`，需要拍板时再附上 `question` 和 `options`。这只是要求，不做强制校验：插件不设置 `output_schema`，所以 Hermes 不需要 `jsonschema`，也不会让子代理返工重写。插件能读到 JSON 就按 JSON 处理（放在代码块里也行）；纯文字回报只要把 `needs_decision` 当作状态写出来（比如 `Status: needs_decision`，或者某一行以它开头），照样算作需要拍板，只是顺带提到这个词不算；其他情况交给助手自己读。如果任务本身指定了 `output_schema`，则原样保留。

已经在跑的子代理，也该听到你的改口。Hermes 不会提醒助手现在有哪些子代理在跑，聊久了或者上下文压缩之后，助手可能忘了，明明是对第一个任务的调整，却另派一个子代理。所以本对话有子代理在跑时，你每发一条消息，插件都会在那一轮附上一句简短说明：列出它们的任务和 id，提醒助手如果这条消息改变了其中某个任务，就用 `delegate_task(action='steer')` 转给它，别另派新的。其他信息一概不列，助手需要时可以自己用 `delegate_task(action='list')` 查。异步结果和插件自己的唤醒轮次不会附这句。

### 子代理不空转、不瞎猜

![子代理反复执行同一条失败的命令：第 3 次警告，第 5 次叫停；下方是带问题和选项的 needs_decision 回报。](assets/promise-3_zh.png)

Hermes 能发现子代理在重复调用工具，但对子代理只提醒、不制止。插件会在子代理的整个运行周期内累计计数（不限于连续重复），并按结果的首行和末行做比对（测试或构建每次第一行都是同样的开场，结果写在最后）；ID、哈希、时刻、耗时和长数字会先抹平，因此就算每次请求 ID 或时间戳不同，只要报错一样就记为同一次重复。子代理改动了文件，计数就从头算起：改完代码再跑同一个测试，是“改一下、测一下”的正常节奏，不算原地打转（写入一模一样的内容不算改动）。当子代理用同一个工具、同样的参数，拿到同样的结果时：

- **第 3 次**：收到警告，要求换思路或直接上报阻碍；
- **第 5 次**：直接叫停，后续工具调用一律拒绝，子代理只能以 `blocked` 状态交卷。

总步数上限则继续由 Hermes 的 `delegation.max_iterations` 把控。

子代理也没法直接向你提问：Hermes 没有给它开放 `clarify` 工具，而且子代理一旦结束就无法恢复。为了不让它瞎猜或硬闯，遇到以下两种情况时，子代理会停下来并以 `needs_decision` 状态回报，附上明确的问题（`question`）和可选项（`options`）：

- **遇到不该由它拍板的选择**：比如两套方案都走得通、要改动生产环境、涉及花钱或删数据、或者做高风险操作却没有回滚手段，而任务交代里又没写明怎么办。如果它漏写了问题，插件会提醒助手去读它的总结。
- **某一步被命令审批或 hook 拦下**，或者卡在一个当前运行里没人能批的审批上。子代理会当场收到提示（若是被 hook 拦下，提示会附在它的下一个工具结果上）：不要重试、不要改写命令、更不要换条路去达到同样的效果；如果任务非它不可，就以 `needs_decision` 把问题带回来。由于某些配置下 Hermes 会自动拒绝子代理的危险命令并显示“用户已拒绝”，提示里也会说明这可能是系统自动拦截，未必是你本人点了拒绝。

当 `needs_decision` 回报送到助手手里时，助手看得到完整对话和记忆：如果答案在前面的聊天、记忆或它能直接查到的事实里已经很清楚，助手会自己拍板；如果确实需要你拿主意（个人偏好、风险取舍、花钱、被拒的危险命令），它会发一条简短的消息把选项列给你。无论哪种方式，拿到答案后助手都会带着决定和前一个任务的记录，重新派一个子代理接着做。要是你已经看到了问题，而到你发下一条消息时助手还没派活跟进，插件会在那条消息里提醒助手一次。

助手自己也会空转：一个子代理失败了，它换汤不换药再派一个，又失败，再派，而你一直蒙在鼓里。所以从你上一条消息算起，同一个对话里已经有 **2 个**子代理没做完就结束（`failed`、`blocked`、`partial`、`interrupted`）时，下一次 `delegate_task` 会被退回一次，并附上它们卡在了哪里。插件会要求助手先告诉你试了什么、卡在哪、打算怎么办，由你来定。你一发消息，计数就清零。以 `needs_decision` 带回问题的、助手自己喊停的、因重启丢失的任务都不算在内；同一轮里再调一次 `delegate_task` 就照常派出。

### 结果有核实、有交代、有记录

![子代理交卷时助手收到的核验说明、任务账本，以及网关重启后的提示。](assets/promise-4_zh.png)

子代理一结束，助手的下一轮对话开头就会收到一条核验说明：

- 子代理报 `completed` 且附有证据时，列出这些证据，提醒助手在向你报喜前先抽查真实状态；
- 子代理空口说完成却没给证据、没做完，或因原地打转被插件叫停时，直接标出警告；如果是因重复被叫停，还会要求助手用一句话告诉你卡在了哪里、接下来准备怎么办；
- 子代理没按要求交 JSON 报告就结束了，或者交的报告里没有 `status`（这两种 Hermes 都照样记为 `completed`）时，账本记为 `no_report`，不算完成：说明里会引用它最后说的话和改过的文件，要求助手先核实现场，别原样再派一次。如果子代理是别的插件通过自己的工具派出去的，它没经过插件的背景材料，说明里会讲明它本来就没被要求交报告；
- 助手自己用 `action='stop'` 主动喊停的任务，会注明是主动停止，不作失败处理。

后台子代理的结果会通过单独的一轮内部唤醒交给助手。如果这轮汇报还在跑的时候你刚好发来新消息，Hermes 会把你的消息并进同一轮，助手往往只顾着回答你的新问题，把刚才跑完的结果忘在一边。为了防止漏报，插件会一直把后台结果标记为**尚未告知你**（`unreported`），直到展示过该结果的那一轮以一次未被你打断的回复顺利结束：

- **如果你发消息后助手又调用了工具**，工具返回时会附带提醒：回答你的问题，并在同一条回复里把后台结果一并汇报；
- **如果助手没再调工具就直接回复了你**，插件会通过 Hermes 的消息注入机制再唤醒助手一次（排在当前轮次之后，绝不插队打断），让它补发一条简短的结果说明；如果上一条回复里其实已经讲过了，助手只需回复 `[SILENT]` 即可静默结束；
- **如果那一轮被 Hermes 直接中断，或未开启唤醒权限**，提醒会自动挂在你发出的下一条消息上。

这期间你每多插进来一条消息，都会触发一次新的提醒，连发几条消息也不会把结果冲掉。每个结果最多触发 **2 次**唤醒，超过 **24 小时**的旧结果不再追报。

最后，每一个派出的任务都会写入 `<hermes home>/plugin-data/super-agent/ledger.db` 的 SQLite 账本：记录任务目标与状态、改过的文件（按 Hermes 为每次写入报告的绝对路径记）、中途通过 `action='steer'` 发出的纠正、实时日志路径、结项详情（摘要、证据、阻碍、待定问题与选项），以及结果是否已经同步给你。因为 Hermes 不能恢复已结束的子代理，同一个对话里派出的下一个子代理会自动在背景材料里拿到前序未完成任务的记录。如果 Hermes 网关在子代理运行中途重启，插件会在重启后第一次处理受管对话时把这些任务标记为丢失（它除了看进程号，还会核对进程的启动时间，所以容器重启后网关拿到同一个进程号、或者整机重启后旧进程号被别的进程占用，也能认出是重启了），并在下一轮明确告诉助手哪些任务中断了、它们动过哪些文件、副作用尚不明确，提醒助手先核实现场再决定是否重派。待发送的提示和尚未告知你的结果也保存在账本中，重启不会丢失。账本为每个对话保留最近 **20 个**已结束的任务，最长保留 **7 天**。

想看看插件在做什么，运行 `hermes super-agent status`（加 `--json` 输出 JSON）。它会列出当前生效的配置、启动自检结果，以及各个对话最近的任务（运行中的排在前面），并标出每个结果你是否已经知道、有没有问题还在等你拍板。这个命令只读：它以只读方式打开账本，也从不把任务标成丢失，因为子代理是否还在跑只有网关自己知道（网关跑在容器里时，在宿主机上运行 status 是看不到网关进程的）。

## 设计原则

- **只跟助手说话。** 插件只在助手的上下文里附加说明；为了补齐被你打断的汇报，也只是发一条内部消息唤醒助手。它从不直接往你的聊天里发消息，跟你说什么完全由助手决定。
- **不搞定时播报。** 没有进度条，也没有定时心跳。每一条提示都由具体的事件触发（一轮开始、工具返回、子代理结束、或一轮结束时仍有结果未告知你），并且只投递一次。
- **零模型调用。** 所有检查都是确定性的普通代码，本身不消耗任何 token。
- **Hermes 的职责仍归 Hermes。** 危险命令审批、过期文件保护、总步数上限、循环提醒，以及把子代理结果送回助手，都继续由 Hermes 负责。插件只补齐它留下的空白。
- **只走公开接口。** 插件只通过 Hermes 的钩子、中间件和插件 API 工作，从不改写 Hermes 自身的代码，因此能通过插件目录的准入检查，也不会和其他插件互相冲突。
- **绝不添乱。** 所有钩子都有异常保护：万一插件自己出错，只记一行日志，绝不阻断正常的工具调用。
- **只在你指定的地方生效。** 只有 `governed_platforms`（默认 `["weixin"]`）里列出的平台，以及从这些平台派出的子代理才受插件管理。定时任务、命令行和其他平台一概不碰。

## 配置

配置项写在 `~/.hermes/config.yaml` 的 `plugins.entries.super-agent.settings` 下：

```yaml
plugins:
  entries:
    super-agent:
      allow_gateway_injection: true   # Hermes 宿主权限，详见“安装”一节
      settings:
        governed_platforms: ["weixin"]
        turn_soft_seconds: 60
        turn_hard_seconds: 120
        terminal_auto_detach_seconds: 30
        handoff_min_context_chars: 120
        worker_repeat_limit: 5
        failed_task_limit: 2
```

| 配置项 | 默认值 | 作用 |
|---|---|---|
| `governed_platforms` | `["weixin"]` | 受插件管理的聊天平台（含从这些平台派出的子代理） |
| `turn_soft_seconds` | `60` | 单轮运行满多少秒时，提醒助手尽快回复或派活 |
| `turn_hard_seconds` | `120` | 单轮运行满多少秒后，在本轮剩余时间内暂停修改文件和跑命令 |
| `terminal_auto_detach_seconds` | `30` | 前台终端命令运行超过多少秒后自动转入后台（填 `0` 关闭） |
| `handoff_min_context_chars` | `120` | `delegate_task` 中 `context` 的最短字符数，不足时每轮退回一次 |
| `worker_repeat_limit` | `5` | 子代理重复相同步骤并拿到相同结果满几次后叫停（提前两次先提醒） |
| `failed_task_limit` | `2` | 从你上一条消息算起，同一对话里有几个子代理没做完就结束后，下一次派活退回一次（填 `0` 关闭） |

所有配置项都可以通过同名环境变量 `SUPER_AGENT_<配置名大写>` 覆盖（例如 `SUPER_AGENT_TURN_SOFT_SECONDS=45`），环境变量优先级高于配置文件。没设 `SUPER_AGENT_` 版本时，旧的 `PROACTIVE_<配置名大写>` 依然会被读取。填入无效值时只会记录一条日志并自动忽略。

## 常见问题

**它会发起额外的 LLM 调用、多花 token，或运行外部守护进程吗？**
插件自己零 LLM 调用，也不运行任何外部守护进程或看门狗（watchdog）；所有逻辑都作为确定性的纯 Python 钩子和 `tool_execution` 中间件在 Hermes 自身进程内执行，只在助手上下文和子代理背景材料里附上几段简短说明。为了补上被你打断的汇报而唤醒助手时，相当于助手多跑一轮简短回复，开销和你自己多发一条消息差不多。

**如何安装和更新？**
安装执行 `hermes plugins install JerryLiu369/hermes-super-agent/super-agent`，启用执行 `hermes plugins enable super-agent`，然后重启网关。后续升级直接运行 `hermes plugins update super-agent` 并重启网关即可。

**会影响定时任务、命令行（CLI）或其他聊天平台吗？**
不会。只有列在 `governed_platforms` 里的平台及其派出的子代理受插件管理，定时任务和其他平台完全按原样运行。

**这里的“Super Agent”是什么意思？插件实现了其中的哪些部分？**
名字来自 DeepSeek Harness 团队 2026-10-31 的文章《Super-agent 设计探索》（[中文原文](https://mp.weixin.qq.com/s/zoS7GlReWPhfCjENGxXCdg) · [英文译文](https://ghost.p2lab.com/exploring-super-agent-design/)）。文中的“super”指的是在干活的子代理之上再放一层调度层，而不是“更聪明的模型”。本插件只实现其中适用于单聊治理的那一部分，其余基础设施交给 Hermes 或明确不做：

| 文章模块 | 本插件的做法 | 交给 Hermes / 非目标 |
|---|---|---|
| Router / Worker 双层 | 主代理本身就是 Router：回合时间预算（60 秒提醒，120 秒暂停改文件和跑命令，`secretary.py`）、终端 30 秒转后台、派活把关与背景材料（`handoff.py`） | 不另起独立的 Router 进程或 profile |
| 事件驱动 | 只对聊天内事件反应（轮次开始、工具返回、子代理结束、结果未汇报） | 外部事件入口（webhook、cron）由 Hermes 负责 |
| 异步多信道 | 子代理后台运行、聊天随时可接话；汇报被打断时通过工具结果或唤醒补报（`reports.py`） | 不做跨渠道任务身份（各会话独立管理） |
| 计算 / 状态 / 执行分离 | 本地 SQLite 账本（`ledger.db`，`ledger.py`）跨网关重启保存任务、待发提示与未送达标记 | 不做存算分离或 BYOM |
| 外部 Watchdog | 子代理原地打转时累计计数叫停（`workers.py`）；网关重启后标出丢失任务（`reports.py`） | 进程级停滞检测与 `delegation.auto_resume` 由 Hermes 负责 |

**非目标：** 自己不调用模型、不直接往用户聊天发消息，也不做外部事件入口、跨渠道任务身份、存算分离或多实例协同。

**能和 hermes-muse 一起用吗？**
可以，不过两者同时装可能会有一点冲突。它们的侧重点不一样：[hermes-muse](https://github.com/xiaohei-info/hermes-muse) 重在“主动”，比如事件驱动的提醒、定时扫描该跟进的事项；Hermes Super Agent 则聚焦于任务派发与结果闭环：把活派得更好，让结果经过核对、最终送到你手里。

**它会取代 Hermes 自带的命令审批或循环检测吗？**
不会，这两项机制照常工作。当 Hermes 的审批拦下子代理的命令时，插件只是及时提醒子代理不要绕路硬试，而是把问题带回来交给助手处理。

**怎么让聊天在长命令或多步任务进行时不卡死？**
装上并启用 `super-agent`。满 60 秒时助手会收到一次提醒：先回复你，或者把剩下的活派给子代理；满 120 秒后，本轮不再允许改文件和跑命令，但读文件、搜索、派活照常。终端命令跑满 30 秒会自动转入后台，插件也会拒绝助手原地等后台任务，所以一次长时间的构建拖不住聊天。

**`delegate_task` 派出的子代理为什么不知道 `MEMORY.md` 和刚说过的话？**
Hermes 派子代理时不带聊天记录，也不给它加载用户和记忆文件，子代理本身看不到这些。凡是放行的任务，插件都会在后面附一份背景材料：你最近 6 条消息的原话、`USER.md` 和 `MEMORY.md`、正在运行的其他子代理及其正在改的文件、本对话最近的未完成任务、几条做事规矩，以及回报方式。

**子代理遇到该由你拍板的选择，或者命令被拦下时怎么办？**
它没法直接问你：Hermes 没给子代理开放 `clarify` 工具，子代理一旦结束也无法恢复。所以它会停下来，以 `needs_decision` 状态回报，附上一个明确的问题和可选项；某一步被审批或 hook 拦下时同样如此，并且会当场收到提示：不要重试，也不要绕路。助手能根据聊天或记忆定的就自己定，确实要你拿主意的就发一条简短消息把选项列给你，然后带着答案重新派一个子代理。

**怎么查看派过哪些子代理、结果如何？**
运行 `hermes super-agent status`。它从账本里列出最近的任务（运行中的在前），包括状态、多久之前、哪个对话、改过的文件、结果是否已经告诉你、有没有问题待你拍板，同时显示当前生效的配置和启动自检结果。`--limit N` 显示更多任务，`--json` 输出 JSON。

**我在后台子代理刚跑完的时候发消息，会发生什么？**
Hermes 会把你的消息并进那轮汇报里，助手往往只顾回答你，把刚跑完的结果忘在一边。插件会一直把结果标成 `unreported`，直到展示过它的那一轮以一次没被你打断的回复结束：助手若又调了工具，工具返回时会提醒它一并汇报；若它没调工具就直接回复了，插件会通过 Hermes 的消息注入再唤醒它一次（需要开启 `allow_gateway_injection: true`），补一句简短说明或回 `[SILENT]`；两种情况都不成立时，提醒会挂在你下一条消息上。

**Hermes 压缩长对话之后会怎样？**
默认（`compression.in_place: true`）下，Hermes 在原来的会话 id 上压缩，插件这边什么都不变，建议保持默认。设成 `compression.in_place: false` 时，每次压缩都会把对话搬到一个新的会话 id 上，而 Hermes 不会告诉插件新 id 接的是哪个对话，所以插件把它当成一个新对话。正在进行的那一轮不受影响：计时、你在这一轮里发的消息和汇报跟踪都会跟过去；压缩之后才结束的子代理也会回报到新 id 上，因为 Hermes 在子代理结束时给出的是对话当前的会话 id。除此之外，插件在压缩前对这个对话知道的东西都会放下，助手手里仍有 Hermes 的摘要和聊天本身：
- 背景材料里只引用压缩后还留着的那些你的消息。
- “本对话正在运行的子代理”那句提醒、两个子代理改同一文件的检查，以及背景材料里的未完成任务，都看不到压缩前派出的任务。正在跑的子代理仍可以用 `delegate_task(action='list')` 查到，所有任务也仍会出现在 `hermes super-agent status` 里。
- 压缩前结束的子代理不再计入“连续 2 个没完成就退回派活”的次数。
- 压缩前子代理提出的问题，不会在你下一条消息时再提醒一次。
- 在发生压缩的那一轮里、压缩之前结束的结果，不会附上“核对证据”的说明；还没告诉你的结果，过了那一轮也不会再重复。结果本身仍由 Hermes 送达。

## 兼容性

- **Hermes Agent** 0.22 及以上（已在 v0.22.7 上验证）。
- 部分功能需要 Hermes 保持默认的 `plugins.isolation: in_process`。设为 `host` 时插件跑在单独的进程里：长命令只会照常在前台运行，被你打断的汇报要等你下一条消息才补上、不会再唤醒助手，`hermes super-agent status` 也用不了，因为 Hermes 在插件宿主进程里不注册插件的命令行命令。启动自检会告诉助手一次。
- 长命令转后台用到了 Hermes 的两个函数（`tools.interrupt.request_yield` 和 `consume_yield`），它们不在 Hermes 公开的插件 API 清单里。如果某个 Hermes 版本挪走了它们，命令会照常在前台运行，启动自检会告诉助手一次。
- **平台**：日常实际使用的是微信；其他平台是对照 Hermes 的平台默认值核对的，没有在真实聊天里跑过。设成 `delegation.gateway_mode: background` 后，所有平台都把子代理放到后台跑。Hermes 默认的 `auto` 下，平台关着中途消息时会在这一轮里直接跑子代理：微信、企业微信（wecom）、钉钉、Signal、WhatsApp Cloud、BlueBubbles、Photon、邮件、短信和 Mattermost 默认就是这样；Telegram、Discord、飞书、Slack、Matrix、WhatsApp 等其余平台默认放到后台跑。子代理的结果在各个平台上都以同样的方式回到助手手里。Hermes 自己的长任务提示（在支持的平台上）是发给用户的，插件只给助手加说明，所以两边不会发出重复的消息。想让插件管别的平台，把它加进 `governed_platforms` 就行。
- **Python** 3.10 及以上，零运行时依赖。
- **CI** 在 Python 3.10 至 3.14 上运行 `ruff check` 与 `pytest`，并针对 Hermes 当前的 main 跑一遍端到端测试。

## 开发

```bash
uv run --group dev pytest
uv run --group dev ruff check
```

当环境中可以导入 `hermes_cli` 时，`tests/test_hermes_e2e.py` 会通过真实的 Hermes 插件加载器运行端到端测试；否则会自动跳过。

```text
super-agent/      插件安装目录（Hermes 唯一会复制的目录）
├── secretary.py      单轮时间预算、30 秒长命令转后台、中途新消息处理
├── handoff.py        派活任务把关、连续失败上限、背景材料拼接、做事规矩与回报方式
├── workers.py        运行中子代理登记、重复步骤叫停、命令被拒时的提示
├── reports.py        结果核验说明、待拍板问题、未送达结果追报、重启后恢复
├── ledger.py         SQLite 任务账本与持久化提示队列
├── preflight.py      启动自检，结果只告诉助手一次
├── cli.py            `hermes super-agent status` 命令
├── prompt.py         受管助手的系统提示词片段
├── context.py        调用方身份识别（受管助手、子代理或定时任务）
├── config.py         配置读取与默认值
├── util.py           文本、JSON 与调用签名辅助函数
├── __init__.py       钩子注册与路由
├── plugin.yaml       Hermes 插件清单与配置定义
└── README.md         Hermes 插件商店页面上显示的精简说明
tests/                按模块对应的单元测试，以及基于真实 Hermes 的端到端测试
assets/               README 与插件商店用的图片，用 src/make.sh 重新生成
```

## 给 AI 读的文档

[llms.txt](llms.txt) 是面向 AI 代理和答案引擎的精简索引，[llms-full.txt](llms-full.txt) 则在单个文件中收录了完整的项目技术参考。

## 许可证

[MIT](LICENSE)
