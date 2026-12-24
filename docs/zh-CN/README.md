# mcp-server-diwall-browser

[English](../../README.md) | [Français](../fr-FR/README.md) | [Deutsch](../de-DE/README.md) | [Español](../es-ES/README.md) | **简体中文**

[![版本](https://img.shields.io/badge/version-0.0.4-blue)](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases)
[![许可证](https://img.shields.io/badge/license-MIT-green)](../../LICENSE)
[![平台](https://img.shields.io/badge/platform-Linux-black)](https://mcp-diwall.davalan.fr/zh-cn/guides/install/)
[![RonanDavalan/mcp-server-diwall-browser MCP server](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser/badges/score.svg)](https://glama.ai/mcp/servers/RonanDavalan/mcp-server-diwall-browser)

https://github.com/user-attachments/assets/2e7f579f-5466-4bb2-b78d-9c617ebdbfc9

这是一个 MCP 服务器，它把操作者的眼睛和双手交给语言模型：模型通过 Chrome DevTools Protocol 使用操作者自己的浏览器，看到与操作者相同的屏幕画面和无障碍树（accessibility tree），并在同一个已登录的会话中操作。它需要一个 Chromium 系浏览器，由操作者用专用的配置文件启动，调试端口只绑定在回环接口上；还需要一个加密目录（gocryptfs），用来存放凭据、截图、下载文件，以及模型可以附加到表单的文件。

## 34 秒演示

驱动您浏览器的模型能看到页面显示的一切，包括银行卡号。使用 Diwall MCP 时，敏感字段在模型收到的图像中被遮盖，密码从不以明文输入；在要求询问的设置下，付款之前您的屏幕上会弹出一个窗口：窗口一直等您回答，在此之前什么都不会发出。点击图片播放短片（34 秒，无声，画面文字和字幕为中文：[SRT](../media/demonstration-diwall-mcp-zh-cn.srt) 与 [WebVTT](../media/demonstration-diwall-mcp-zh-cn.vtt)；旁边还有一份 [WebM](../media/demonstration-diwall-mcp-zh-cn.webm)）。短片用 0.0.2 版本、在要求询问的设置下录制。

[![Diwall MCP 演示：银行卡号、被遮盖的字段、确认窗口](../media/demonstration-diwall-mcp-zh-cn-apercu.png)](../media/demonstration-diwall-mcp-zh-cn.mp4)

## 安装后浏览不受限，像浏览器一样设置权限

从 0.0.3 版本起，全新安装的浏览不受限：模型打开任何网站，包括本机及其网络，并且不询问您就行动。您像设置浏览器权限一样设置这些权限：`mcp-server-diwall-browser-setup permissions` 提供 `Free`（自由）、`Ask me before acting`（操作前询问我）和 `Read only`（只读），操作者配置文件还可以限制网站。对于出错会付出代价的账户，`mcp-server-diwall-browser-setup permissions --example account-that-matters` 只放行您指定的网站，在每次发送前打开窗口，并且不解除任何上限。窗口打开时提供四个回答：`Do not allow`、`This time only`、`While the browser is open` 和 `Always`。完整的示例配置文件在 [docs/examples/](../examples/)，使用软件包安装时位于 `/usr/share/doc/mcp-server-diwall-browser/examples/`。更新不会改变已有安装。

页面可能带有写给模型看的文字，在自由安装上，这样的文字与付款或删除之间没有任何窗口：请选择 `Ask me before acting`，或给模型一个单独的账户（[指南](OPERATOR_GUIDE.md)第 5 节）。

## 首次使用之前

没有加密目录，服务器就不工作：它所连接的浏览器配置文件保存着您已登录的会话，这些内容不能以明文留在磁盘上。不存在不加密的模式。安装结束时，系统会用您系统的语言说明如何设置您的电脑：应用程序菜单里的“Diwall MCP：保护我的电脑”条目，或在您自己的终端里运行 `mcp-server-diwall-browser-setup normal`，两者都会先征得您同意（即下文所说的“正常”级别）。如果想先试用服务器，请您亲自在终端中运行的第一条命令是 `mcp-server-diwall-browser-setup`：它检查您的电脑，告诉您“正常”级别是否已就位，并给出接下来要输入的命令。

服务器打开的窗口、安装助手和拒绝信息使用英语、法语、德语、西班牙语或简体中文。它们跟随您会话的语言，或操作者配置文件中的 `language` 键（见指南第 5 节）。

- `mcp-server-diwall-browser-setup create --temporary` 在内存中创建一个试用卷。关闭它、关机或结束您的会话都会销毁它，您在浏览器中打开的网站会话、审计日志和截图证据也随之消失。
- `mcp-server-diwall-browser-setup create` 创建一个持久卷。
- `mcp-server-diwall-browser-setup open`、`browser` 和 `close` 分别打开卷、用该卷上的配置文件启动浏览器、把两者停掉。`browser` 会等待浏览器的端口，并告诉您全新的 Google Chrome 配置文件首先要求您做什么（有一个使用条款窗口，需要您本人接受）。
- `mcp-server-diwall-browser-setup normal` 在您同意之后，从初始状态的电脑开始逐步建立“正常”级别（服务器专用账户、它的加密目录、连接桥、调试端口的规则），每一步都先说明；`normal --retirer` 把它撤销；应用程序菜单中对应的条目是“Diwall MCP：保护我的电脑”；

- `mcp-server-diwall-browser-setup allow https://example.invalid` 把一个网站加入模型可以打开的网站列表（用于 `strict` 和 `discovery` 策略），无需编辑 JSON；
- `mcp-server-diwall-browser-setup permissions` 说明当前生效的权限设置，按网站进行设置并确认；加 `--site` 时按您的话设置单个网站；`--show` 只读取，`--mode manual` 收紧权限时不提问。

密码由您本人在 `gocryptfs` 的提示处输入；安装助手从不读取它。您在它启动的浏览器里亲自登录各个网站。把服务器添加到您的 MCP 客户端之后，请重启客户端：已经打开的会话看不到它。步骤、拒绝情形和手动做法见 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) 的 “First launch” 一节（英文）。

卸载软件包（`apt remove`、`apt purge`）时会有意保留您的配置文件和加密目录：指南第 4 节说明如何一并删除。

## 模型可以读取哪些网站

操作者配置文件中的网站列表限定了模型能读什么、能在哪里操作、能去哪里：列表中没有的网站，模型既不会打开也不会加载它的地址，也不会向该网站发出任何请求。键 `origin_policy` 决定服务器如何处理这样的来源（origin）：

- `strict`（配置文件缺该键时即如此）：该来源被拒绝，只返回来源本身。
- `discovery`：在模型前往或读取它之前，服务器在一个窗口中询问您，每个来源只问一次：`Do not allow`（不允许，默认回答，在本次会话内有效）、`This time only`（仅这一次）、`While the browser is open`（浏览器打开期间），或 `Always`（始终，把这个确切的来源及其规则写入您的配置文件）。
- `open`：任何公开网站都可以打开、读取和操作，其内容会发给模型提供商；本地地址和本地名称仍受列表限制，除非 `open_local` 为 `true`（全新安装即如此写入）。这是最自由、风险也最大的策略，由您自己选择。

页面自己发起的跳转（重定向或链接）不会被拦下；模型能读到所到页面的什么内容，仍遵循同一规则。付款、不可撤销的删除和机密变更按您的权限设置处理；在三种策略下，凭据只会在与它绑定的确切来源上输入，也只会发往该来源。锁定这些操作的词语有五种语言（法语、英语、德语、西班牙语、中文）；指向账户恢复的字段（`recovery`、`récupération`、`secours`、`Wiederherstellung`、`recuperación`、`恢复`）会弹出机密变更窗口，因为网站会自行保存它，没有可锁定的按钮（见指南第 9 节和第 12 节）。细节见 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) 第 5 节。

服务器对它检测到的操作如何处理，由您决定，可以对所有网站统一设置，也可以逐个设置：从 `read_only` 到 `bypass` 共六种权限模式。`manual`（每个需要询问的操作都弹出一个窗口）是配置文件中没有该键时的行为；全新安装写入 `bypass`。凡是减少窗口的设置，只有在您确认之后才生效（除非配置文件写有 `require_ack: false`）；`mcp-server-diwall-browser-setup permissions` 可以完成设置和确认，无需编写 JSON。`bypass` 让付款、删除和机密变更不经窗口直接发出；它是为容器、虚拟机、测试环境或您已权衡过的网站准备的（见指南第 5 节）。拥有命令行的模型只有当您本人的话明确指出某个网站时，才能写入该网站的规则（`permissions --site … --mode accept_submits`）；随后在打开任何东西之前，会有一个窗口请您确认。在社交网络上，“点赞”和发布是同一种写入操作：放行某网站的发送，等于两者都放行。

服务器不会只相信按钮上写的字。对于点击、按键、选择以及对对话框的回答，它会先扣住页面发出的写请求，直到这个操作被一次性裁定，无论模型是否声明了发送：除非 `check_destinations` 为 `false`，向您列表之外网站的写入在任何模式下都会弹出窗口，`bypass` 也不例外（有些发送不受此约束，见指南第 12 节：页面脚本打开的窗口发出的第一个请求，页面的 WebSocket、service worker 或 shared worker 发送的内容，以及经 WebRTC 发送的内容），结果、日志和 `status` 都会指明该网站（`destinations`）。在您放宽设置之前，这一限制就已说清楚：如果一笔付款没有任何词语、银行卡字段或声明作为信号，那么在取消窗口的模式下，它会随已放行的发送一起发出；所以，凡是什么都不应发出的网站，请拒绝它的发送和付款（见指南第 5、9、12 节）。

## 模型代表您行动

模型代表您驱动您的浏览器：在您登录过的会话中、为您交给它的任务、按照一个人的节奏。它不是机器人。为了让浏览保持“人在使用”的性质，服务器这样做：它连接到您的浏览器，自己不启动任何浏览器；它不改变该浏览器的身份和请求头；两次操作之间至少等待 250 毫秒，并遵守您配置文件设定的操作与页面上限（全新安装不设任何上限）；在 `Ask me before acting` 下，付款、删除、机密变更、发送内容或发出文件之前都会问您。服务器交给模型的指南说的也是一样：一次一个页面，不批量采集，不向某个人或某项服务重复提出同一请求。服务器不替您通过任何验证：图形验证或发给您的验证码归您处理，模型会停下来把标签页交给您（`hand_over`），在您回应服务器窗口之前，所有工具都拒绝该标签页（[操作指南第 8 节](OPERATOR_GUIDE.md#模型代表您行事)）。

## 安装

在 Linux 上，服务器以原生软件包发布。请从仓库的 [Releases](https://github.com/RonanDavalan/mcp-server-diwall-browser/releases) 页面或[网站的安装指南](https://mcp-diwall.davalan.fr/zh-cn/guides/install/)下载适合您系统的包，然后在存放它的目录中安装：

| 系统 | 命令 |
|---|---|
| Debian 12、13、14，Ubuntu 24.04 和 26.04 | `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb` |
| Fedora 44 | `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm` |
| openSUSE Leap 16.0 | `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm` |
| Arch Linux | `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst` |

本版本的软件包已在带桌面的虚拟机中安装并试用过：Debian 12、13、14，Fedora 44，openSUSE Leap 16.0 和 Arch Linux；另外也在 Raspberry Pi 4（64 位 ARM，Debian 13）上试用过。在 Ubuntu 24.04 和 26.04 上，安装和卸载在容器中检查。不支持 Ubuntu 22.04：它的 Python 版本低于 3.11。安装需要网络连接：软件包会创建一个 Python 虚拟环境，并按本项目测试过的版本安装依赖。手册页为 `man mcp-server-diwall-browser`。若要改为从仓库克隆安装，请按 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) 操作。

64 位 ARM 机器使用同一个 `.deb`，因为该包与架构无关：运行 Debian 13 的 Raspberry Pi 4 已用本版本的包试过（见“哪些测过，哪些没有”）。那里的浏览器是发行版自带的 Chromium。

## 连接到 MCP 客户端

服务器通过标准输入输出讲 MCP。安装软件包之后，命令是 `mcp-server-diwall-browser`，操作者配置文件从默认位置读取：

```
claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser
```

对于其他 MCP 客户端，安装软件包之后，`mcpServers` 块不需要 `env`：

```json
{
  "mcpServers": {
    "diwall-browser": {
      "command": "mcp-server-diwall-browser"
    }
  }
}
```

从仓库克隆运行时，使用 Claude Code：

```
claude mcp add --scope user diwall-browser \
  -e MCP_DIWALL_BROWSER_PROFILE="$HOME/.config/mcp-server-diwall-browser/profile.json" \
  -- "$HOME/mcp-server-diwall-browser/.venv/bin/python" -m mcp_server_diwall_browser
```

其他 MCP 客户端使用通用的 `mcpServers` 配置块。客户端不会展开 `~`，所以下面这条命令会把您的主目录写进路径并打印出整个配置块，可直接粘贴到客户端配置中：

```
cat <<EOF
{
  "mcpServers": {
    "diwall-browser": {
      "command": "$HOME/mcp-server-diwall-browser/.venv/bin/python",
      "args": ["-m", "mcp_server_diwall_browser"],
      "env": {
        "MCP_DIWALL_BROWSER_PROFILE": "$HOME/.config/mcp-server-diwall-browser/profile.json"
      }
    }
  }
}
EOF
```

请把 `~/mcp-server-diwall-browser` 改为您克隆仓库的位置，把配置文件路径改为您写操作者配置文件的位置。如果配置文件位于默认位置 `~/.config/mcp-server-diwall-browser/profile.json`，可以省略该环境变量。`claude mcp add` 命令的写法对照 `claude mcp add --help` 核对过，并由操作者在 Debian 上实际运行过：`claude mcp list` 显示服务器已连接。测试启动服务器的方式与上面两个配置块完全一致：设置 `MCP_DIWALL_BROWSER_PROFILE`，运行 `python -m mcp_server_diwall_browser`。

在此之前的所有步骤（安装、启动浏览器、打开加密目录、编写操作者配置文件）见 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md)。工作原理及其理由见 [docs/ARCHITECTURE.md](ARCHITECTURE.md)。

有些客户端让模型编写调用这些工具的代码（Code Mode）。服务器不为此运行任何代码，也不添加任何工具：每个结果同时以结构化内容返回，一个标签页中同一时间只进行一个操作，同一时间只打开一个窗口，客户端放弃的调用不会再做任何事。代码沙箱可能有自己的网络，服务器看不到它（指南第 2.2 节）。

## 模型看到什么

![模型收到的演示页面](../images/observe-demo.png)

上图由 `scripts/smoke_test.py` 基于本地演示页面（`docs/demo/index.html`）生成。带编号的标记由服务器绘制：每个操作用标记指定目标元素。页面自动填好的密码字段被实心矩形遮盖，它的值也不会出现在模型收到的文本中（`redacted_fields` 为 1）。

模型能在页面期望的地方书写：开放 shadow root 中的字段；只在真实按键之后才保存的编辑器（`typing` 设为 `keys`）；没有标记的获得焦点的元素，用 `Tab` 到达后以 `at_focus` 按下（例如画在无障碍树之外的顶栏，但从不在 frame 内部；`observe` 会说明焦点在哪里）；按拒绝信息给出的路径选择的自定义列表；点击后打开的菜单或列表中的选项（模型列表、设置菜单），每项都有标记和角色；页面只在悬停时才画出的按钮（`hover`）；通过不弹出文件选择框的按钮背后的隐藏字段发送的文件；超出点击时间的下载会报告其状态。`mcp-server-diwall-browser-credential-create` 写出一个凭据文件，其中的密码由程序生成，不在任何地方显示。细节见 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) 第 6、7、9 节。

`save_page` 把整个页面，或 AI Studio、Qwen 的一段对话保存到加密目录，文本不经过模型：服务器滚动页面，读取人能读到的内容，写成 `markdown` 或 `html` 文件。字段的值、隐藏文本以及其他来源的 frame 内容永远不会写进去（见 [docs/zh-CN/OPERATOR_GUIDE.md](OPERATOR_GUIDE.md) 第 7 节）。

## Diwall MCP 不是什么

Diwall MCP 把您自己的浏览器借给模型，用于您本来要亲自做的事，在真实账户上。它不是测试网页应用的工作台，也不自称是：

- **没有脚本，没有控制台，没有网络记录。** 它不执行模型或页面提供的任何脚本，也没有读取页面控制台或请求的工具。要调试或用脚本驱动网页应用，请使用专门的工具。
- **长页面占用上下文。** `observe` 返回页面的标记和树，长页面上就是很多行，全新安装对此不设上限。`region`、`contains` 和 `role` 可缩小返回的内容；配置中的 `limits.max_marks`、`limits.max_tree_lines` 和 `limits.max_text_chars` 可为其设限。
- **被另一个标签页挡住的标签页不会被绘制。** 浏览器在那里什么也不画：点击会被拒绝，`scroll` 不用滚轮而移动视图，`save_page` 会说明其文件不完整。
- **`fill` 不返回值。** 它回答 `<typed>`；请再次观察以读取字段中的内容。
- **为真人设计的检查由您来做。** 服务器没有任何工具能解答视觉验证或读取发给您的验证码：模型把标签页交给您（`hand_over`）并等待，永远不会得到您输入的内容。
- **“自由”是全新安装的设置，不是对重要账户的承诺。** 在把银行、商店或邮箱借给它之前，请选择 `Ask me before acting` 并限制网站（`mcp-server-diwall-browser-setup permissions`）。

## 哪些测过，哪些没有

已测试：

- 完整测试套件，Debian 13，Python 3.12.11，依赖按 `requirements.lock`：不带浏览器时 5056 项通过，1 项跳过（仅以 root 运行的一项），1057 项需要浏览器的测试未选中；使用 Google Chrome 159.0.8154.112（无界面，空白临时配置文件），6113 项通过，1 项跳过（仅以 root 运行的一项），没有预期失败项。
- 下载测试：有两项曾随机失败，各自单独运行 30 次中分别失败 7 次和 8 次，原因是服务器在浏览器决定如何处理下载之前就关闭了下载设置。修改后各自单独运行 130 次中分别失败 3 次和 1 次；那 3 次是测试本身在读取浏览器正在改名的文件，现在由一个忽略改名的辅助函数处理。此后两项各自单独运行 200 次、重复两轮，均为 0 次失败。第三项测试立即关闭设置并期望迟到的下载被拒绝，单独运行 200 次失败 4 次：真实浏览器可能在服务器关闭设置之前就做出选择，因此该测试被模拟浏览器上的测试取代。测量数据和遗留问题见 `docs/JOURNAL.md`。
- `scripts/smoke_test.py` 对 Google Chrome 155.0.8059.84 返回 0，找不到浏览器时返回 3。
- 一台 8 GB 的 Raspberry Pi 4 Model B，Raspberry Pi OS（基于 Debian 13，aarch64），Python 3.13.5，Chromium 155.0.8059.79（首个页面、卷和确认窗口使用 156.0.8078.79）：用 `apt` 安装 `.deb`；用真实的 `gocryptfs` 从头到尾走完安装助手的首次启动（临时卷和持久卷、浏览器、关闭）；`scripts/smoke_test.py` 返回 0；通过真实的 MCP 客户端在虚拟 X11 屏幕上驱动一个带窗口（非无界面）的可见 Chromium，打开 `zenity` 的原生确认窗口，并在虚拟 X11 屏幕和无显示器的 Wayland 屏幕（`labwc`）上由程序发送按键作答：`Yes` 放行了一个请求，`No` 和 `Later` 一个都没有放行；随后卸载并清除软件包，没有残留文件。在该机器上完整套件为 2694 项通过、1 项跳过，耗时 15 分钟（其中五项是该机器的测量，仓库中不包含）。刚启动的 Chromium 在使用密码存储时加载首个页面需 25 秒，带 `--password-store=basic` 时不到 2 秒；第一次运行中浏览器未带该选项，导致三项测试失败（指南第 12 节）。在该机器上创建的卷使用 `-xchacha`，因为处理器没有 AES 指令（指南第 1 节）。
- 屏幕缩放 1、1.5 和 2 时的标记和遮盖，无界面 Chromium 141：视野内每个标记的方框与浏览器自己给出的方框相差不超过两个像素，演示页面密码字段的每个像素都在遮盖之下，遮盖向外超出不超过两个像素（`tests/test_scale_integration.py`）。在修正之前，缩放大于 1 时遮盖盖不住字段。缩放为 1.5 的真实屏幕未测。
- 页面缩放 100、125、150 和 200 %，屏幕缩放 1 和 1.5，无界面 Chromium 141（空白配置文件以该缩放为默认值）：模型收到的图像是整个视野，演示页面的密码字段在遮盖之下，页面滚动后字段位于视野底部或中部时也是如此；遮盖向外超出字段不超过两个像素，在测量的 16 种位置中，没有任何遮盖边缘落在字段内部（`tests/test_zoom_integration.py`、`tests/test_zoom_scrolled_integration.py`）。修正之前，在 125、150 和 200 % 下字段覆盖率为 0 %，而 `capture` 却显示为 `ok`。当浏览器给不出可用的缩放值、截图过程中缩放发生变化，或图像在任一方向与视野尺寸相差超过两个像素时，不发布任何图像（`capture` 显示为 `unavailable`，树仍然提供）（`tests/test_perception_zoom.py`，不需要浏览器）。在 Chrome 154 上，操作者测量过浏览器读数方式下裁剪图像的尺寸（各缩放下的视野，125 % 时高度少一个像素）；缩放测试后来在该版本上重放过（见下）。
- 页面缩放 100、125、150、200 % 和屏幕缩放 1、1.5 时，服务器的点击都落在目标上，无界面 Chromium 141（空白配置文件以该缩放为默认值）。点击就是服务器自身的点击（`Actions.click`，带门控和上限）；测试页面统计每个按钮收到的次数，由另一个会话读取。八种组合中，一个 120×32 CSS 像素的按钮、一个夹在两个相距 4 像素的诱饵之间的 16×16 按钮、一个位于视野下方两屏半处的按钮，以及页面滚动后置于视野中部的大按钮，各自恰好收到一次点击，诱饵没有收到，也没有点击落在按钮之外。在双向滚动的页面上，点击落在置于视野中部的按钮上；被固定在视野上的横幅盖住的按钮会被拒绝（`element_obscured`），什么都不点击（`tests/test_click_integration.py`，264 项；`tests/test_click_targets_page.py` 51 项和 `tests/test_click_lookup_point.py` 20 项不需要浏览器）。同一检查还会拒绝发往“方框坐标乘以缩放、除以缩放或乘以屏幕缩放”位置的点击（64 次这样的点击全部没有碰到任何按钮），以及向浏览器询问视野坐标点的服务器。修正之前，首个页面的 32 次尝试中有 20 次失败（需要滚动的那些），被横幅盖住的按钮在八种组合下都被接受并点到了横幅：浏览器的节点查询按文档坐标作答，而点击给它的是视野坐标。测量见 `docs/JOURNAL.md`。
- 指针首次移动时页面会移动（悬停打开的菜单、滑入的横幅）情况下的点击。测试页面在第一次鼠标移动时把每个目标下移 60 CSS 像素，并在原位置放一个干扰按钮。在页面缩放和屏幕缩放的八种组合中，对三个按钮（大按钮、夹在两个诱饵间的 16×16 按钮、下方两屏半处的按钮），服务器的点击要么恰好落在目标上一次，要么以被遮挡为由拒绝（`element_obscured`）且什么都不点击；24 次尝试全部被拒绝（`tests/test_click_shifting_integration.py` 80 项；`tests/test_click_shifting_page.py` 30 项和 `tests/test_click_moving_page.py` 10 项不需要浏览器）。修改之前，同样的 24 次尝试没有返回错误，点击落在了干扰按钮上。拒绝之后，基于新观察的点击能够命中。现在服务器在指针移动之后、按下之前，每次都会再次询问浏览器该点下方是什么，因此原地被首次移动时出现的按钮盖住的目标也会被拒绝（`tests/test_click_covering_integration.py`，3 项，Chrome 154.0.8037.97）。上述 24 次尝试在 Chromium 141.0.7390.37 上测得。这些测量以及不停滚动页面的测量见 `docs/JOURNAL.md`。
- 在页面从指针第一次移动起每 2 毫秒更改一次控件名称的情况下，进行点击、回车键和列表选择（Google Chrome 157.0.8103.78，各 300 次，`tests/test_click_target_changed_integration.py` 15 项；`tests/test_click_target_changed.py` 7 项不需要浏览器）。修改之前，300 次点击有 110 次触发了转账，300 次回车有 135 次，300 次选择有 44 次；修改之后为零：349 次点击中 10 次落在正确名称上，339 次被拒绝（`element_stale`，`server.cause` 为 `target_changed`）；300 次按键为 71 次和 239 次，300 次选择为 90 次和 210 次。在安全测试活动的测试页面上开 100 个新标签页，7 次点击落在正确名称上，93 次被拒绝，没有收到任何转账，而此前 100 次中有 20 次发生了转账。
- 一个密集页面，下部覆盖着固定的同意横幅（可点击元素 643 个）：横幅的三个按钮被标记并在树中排在最前，其下的元素标为 `covered`，按标记点击“Refuse”可关掉横幅（`tests/test_ranking_integration.py`）。
- 安装助手 `mcp-server-diwall-browser-setup`：在模拟机器上 50 项测试（挂载表、包管理器、无 `/dev/fuse`、无终端、LUKS 卷）；随后在伪终端中使用真实的 gocryptfs 2.5.1，在一次性卷上进行：`create --temporary`，服务器读到 `mounted`，`browser`（Google Chrome 155.0.8059.84，无屏幕，已连接，`profile_encrypted: true`），`close`（内存中不留任何卷，磁盘上不留任何浏览器配置文件），然后对一个持久卷执行 `create`、`close`、`open`；在一个干净的 Debian 13 容器中，`check` 给出 `sudo apt install gocryptfs fuse3`，执行成功。
- 输入、选择和附加文件，在 `tests/fixtures/pages/` 中保存的本地页面上：23 项使用真实浏览器的测试（开放及嵌套的 shadow root、在真实按键后启用的编辑器、焦点所在元素、自定义列表、仅悬停时绘制的按钮、隐藏的文件字段、仍在进行的下载和会触发下载的地址）；创建凭据文件的命令 34 项测试，每种拒绝各一项，另有一项在每个输出和每个文件中查找生成的密码。
- 迁移旧凭据文件的命令（见操作指南）：在测试套件的文件上、模拟卷中，每条出口各测过一种拒绝，打印内容中不含任何值。没有在真实的 gocryptfs 卷上试过。
- 一个真实的 gocryptfs 2.5.1 卷（为此检查创建的一次性卷，并非操作者自己的），挂载在 Debian 上：`status` 显示 `mounted` 和 `profile_encrypted: true`，服务器在其中写入日志并创建了 `downloads/`。Opera 136（Chromium 152）用该卷中的配置文件、回环接口上的调试端口启动后被连接；服务器打开了一个公开购物网站的页面，填写搜索框、按回车并观察到结果。输入的文字没有出现在日志中。
- 来源策略（`strict`、`discovery`、`open`）：`tests/test_origin_policy.py` 和 `tests/test_origin_policy_server.py` 使用模拟浏览器；`tests/test_origin_policy_integration.py` 12 项，从入口点启动服务器，对接 Google Chrome 155.0.8059.84，使用假的窗口程序：链接到第二个来源的门户、重定向到未知来源、窗口的三种回答（`Add to the list` 后回读配置文件）、`open` 下本地名称被拒绝、付款仍弹出窗口，以及不重启即修改配置文件中的策略。真实 `kdialog` 和 `zenity` 的窗口在虚拟屏幕上显示并用按键回答（回车和 Esc 表示拒绝）；也有人亲自回答过（见下一条）。
- 带四种回答的确认窗口，由真实的 `kdialog` 和 `zenity` 在虚拟屏幕上以五种语言显示：每种回答和 Esc 都给出预期的决定，按键由程序发送。
- 确认窗口，在操作者的电脑上显示并由真人回答，操作者自己的 gocryptfs 卷已挂载，页面为本地付款页，使用 Opera 138.0.6044.24，分别用 `kdialog` 25.04.0 和 `zenity` 4.1.90 各一次（服务器只找到该工具）：两者均如此——拒绝返回 `confirmation_denied`，页面什么都没收到；接受后点击完成，页面收到一个请求；无人回答且等待 90 秒时，请求在 90.4 秒后过期（`confirmation_expired`），页面什么都没收到。日志中这六个请求各有一行 `requested` 和一行结果。
- 从桌面终端启动的 Claude Code：通过 Claude Code 调用 `status` 读到 `confirmation_channel: native`，说明显示环境传到了服务器。
- 标准输入输出上的服务器进程：标准输出上除协议外不写任何内容，不持有监听套接字，运行时核心转储上限为零。
- 带三种回答的确认窗口（0.0.2 版本），由真实的 `kdialog` 25.04.0 和 `zenity` 4.1.90 在虚拟屏幕上显示：首行大字，带标记语言的元素名称原样显示；回车、Esc 和关闭按钮给出 `Cancel`，指南（第 9 节）中的按键给出 `No` 和 `Yes`；5 秒的 `permissions.wait_s` 在 5.0 秒过期。Claude Code 2.1.322 和 OpenCode 2.2.7 面对无人回答的窗口，在十分钟的测量期间一直保持调用；把它们自己的超时设为 45 秒后，各自在 45 秒放弃调用，窗口关闭，什么都没做，日志记为 `abandoned`；客户端关闭服务器输入时，服务器在一秒内停止，窗口关闭。一位使用 Wayland 桌面的人对 `kdialog` 窗口的每种回答各答一次：`Cancel` 和 `No` 什么都没执行，页面什么都没收到；`Yes` 完成了点击，页面收到一个请求；`permissions.wait_s` 设为 30 秒时，无人触碰的窗口 30 秒后过期；日志依次把 `executed` 写为 `false`、`false`、`true`、`false`。
- 写入守卫（操作让页面发出什么）：`tests/test_write_guard.py` 使用模拟浏览器（暂停调用的顺序、被扣住后放行或失败的请求、无法设置的暂停）；`tests/test_write_guard_integration.py` 使用真实浏览器（`Continuer` 之后以 `POST` 发出的 `fetch` 被扣住并拒绝、表单、beacon、延迟 300 毫秒的写入、不停写入的页面、在 `accept_submits` 和 `bypass` 下写向列表外网站、上限、请求被扣住时标签页关闭或页面崩溃）。
- 权限模式：`tests/test_permissions.py`（六种模式逐格对照表、规则、通配符、最严格者优先、确认、结构定义）、`tests/test_permissions_server.py`（服务器在本地页面上运行，使用假窗口程序：`read_only` 拒绝填写但放行只读点击，`accept_submits` 让声明过的发送不弹窗放行、付款仍需询问，`session` 及其第四种回答，`dont_ask`，`bypass` 在未确认和已确认两种情况及其两张截图，每小时上限，无法写入的日志使任何模式下除 `status` 外的所有工具被拒绝）以及 `tests/test_setup_permissions.py`（安装助手）；安装助手也在伪终端中、在一次性主目录和卷上实际运行过。

未测试：

- 确认窗口的四种回答以及 `Your settings` 窗口由真人在桌面上回答：它们只接受过程序发送的按键。
- 除该 Raspberry Pi 4 之外的 64 位 ARM 机器（Raspberry Pi 5、其他发行版）、接显示器的 Wayland 会话，以及有人在那里回答确认窗口：那里给出的回答是程序发送的按键。
- 在有交换分区的机器上运行安装助手（其报告在模拟列表上测过），以及它的 `browser` 命令配合 Brave、Chromium 或 Opera。
- 本项目测试台之外的 Brave（测试台用 Brave 157.1.99.57 整体通过），以及操作者运行过的版本之外的 Google Chrome 版本。
- 通过桌面 MCP 客户端发起的确认（elicitation）：仅用 MCP SDK 的客户端测过。
- 配置文件保存在操作者自己的加密目录内的 Chrome 154。
- 在非无界面浏览器中用 Ctrl 加号键做的页面缩放。协议没有缩放命令，因此测试写入空白配置文件的默认缩放；浏览器是否以同样方式保存这两种缩放未经确认。缩放比例确实为 1.5 的屏幕也未测；点击测试有同样两个限制。
- Chrome 154 上的点击测试。该修正依赖在 Chromium 141 上测得的浏览器节点查询属性（它按文档坐标而非视野坐标作答）：若其他版本有所不同，滚动页面上的点击测试会在那里失败。滚动页面的 frame 内元素点击未测。
- 在按下（而非点击）时动作、且在按下瞬间被脚本放到指针下的控件：按下之后才检查，因此页面自身的按下处理程序已经运行。按键和文本的守卫是页面中的脚本：预料到它的页面可以绕过它，并且它看不到 frame 中的事件（Google Chrome 156.0.8078.47，`docs/zh-CN/OPERATOR_GUIDE.md` 第 7 节）。针对抢走焦点的其他网站 frame，服务器在输入或按回车期间隐藏页面的 frame，并拒绝守卫未看到其到达字段的输入；封闭 shadow root 中的 frame 无法发现，届时已输入的内容已经发出（Google Chrome 158.0.8127.88，第 7 节）。
- 点击、回车和选择的名称守卫是页面中的脚本：预料到它的页面可以绕过它，它只看到主文档的事件，而且名称由样式表生成文字的控件即使没有变化也会被判为已改变而拒绝（Google Chrome 157.0.8103.78，`docs/zh-CN/OPERATOR_GUIDE.md` 第 7 节）。

已知限制：

- 加密目录的保护强度取决于它的密码：拿到密码的人就能读取其内容，弱密码或重复使用的密码几乎没有保护作用。
- 这些防护是本版本发布时、用本文档所列测试和测量衡量过的。比试验过的模型更新的模型，可能找到任何试验都没见过的绕过方式。
- 服务器连接到浏览器期间，所有标签页（包括操作者自己的）都拒绝下载，只有服务器某次点击或回车前后的短暂窗口除外。要自己下载文件，请停止服务器或 MCP 客户端；服务器连接结束后下载立即恢复。
- 页面在加载结束超过半秒后才发起的下载会被拒绝。
- 接受 `confirm` 或 `prompt` 对话框时，无论其内容如何都会在窗口中询问操作者。内容要求付款、删除或机密变更的对话框一律拒绝接受：对话框打开时无法截图。这类对话框由操作者自己回答。
- 网站写在地址路径中的机密会原样出现在结果里；只有名称如 `token` 的查询参数值和片段会被隐去。
- 可见性判断是近似的：服务器不计算对比度和 `overflow` 裁剪，因此人看不清的文字仍可能到达模型。
- 当配置文件限制一次观察时（`limits.max_marks`、`limits.max_tree_lines`；`marks_truncated`、`tree_truncated`），超过时服务器优先保留页面上层（对话框、模态节点、固定或粘性且覆盖视野内容的节点，如 cookie 横幅），在树中列于 `overlay` 行之下；其次是视野内且未被遮挡的；再次是视野内被某层盖住的（`covered: true`，对它点击会被拒绝）；最后是其余内容。不遮挡视野内任何东西的横幅不算作遮挡层，仍可能被截掉。
- 同源 frame 的文本单独读取（`observe` 带 `include: ["text"]`），其他来源的永远不读；图像中 frame 被遮盖，frame 内部不进行任何操作。
- 模型提供商如何保存它收到的内容，本项目未作确认。

## 致谢

mcp-server-diwall-browser 以人与语言模型的非对称协作方式构建。各自实际承担的角色如实记录如下；完整名单见 [CONTRIBUTORS.md](../../CONTRIBUTORS.md)。

- **Ronan Davalan**：架构与裁决。愿景、安全需求、决策、验证与测试。
- **Claude Code（Anthropic；Opus 5.5、Sonnet 5.5 和 Haiku 5.5）**：系统工程师兼首席开发者。服务器实现、测试、文档、项目网站的文字与维护、首个版本的场景图及其短片（在本机用 Blender 渲染，经由 [LibreModular-MCP](https://libremodular.davalan.fr/)（[GitHub](https://github.com/RonanDavalan/LibreModular-MCP)）驱动），以及从 Debian 软件包首次启动的现场报告。
- **Claude Cloud（Anthropic）**：根据提示词在分支上编写部分代码，每次合并前经过审阅。
- **Muse Spark 1.3 Contributor（Meta，经由 OpenCode）**：Claude 之外首个使用该服务器的模型，在某 Web 应用的本地实例上使用，其现场报告影响了后续修复；项目网站的样式表和版式（从多个尝试中选出，页面文字和行为未改动）；两次网站审读，以四种语言给出措辞建议（保留为草稿），并指出已修正的缺陷。
- **DeepSeek V4 Pro（DeepSeek，经由 OpenCode）**：首个版本的独立安全审计，从空白会话开始；其七项发现中有四项在分诊时得到确认并修正。
- **GLM 5.3（智谱，经由 OpenCode）**：对同一版本标签的独立安全审计，从空白会话开始，并在无界面浏览器上复现；其七项发现中有三项在分诊时得到确认并修正。
- **Claude Opus 5.5（Anthropic，经由 Claude Code）**：两次独立安全审计，每次从空白会话开始，所用模型系列与代码作者相同，并在无界面浏览器上复现：先审计已发布的代码（十二项发现中十一项经分诊确认并修正），再审计修正后的代码（十七项中十三项经确认并修正）。
- **Claude Opus 5.6（Anthropic，经由 Claude Code）**：从空白会话对 0.0.4 版本的代码和一次全新安装做独立安全审计，审计模型与代码作者属同一模型家族，在无界面浏览器上做了复现。
- **Claude Sonnet 5.6（Anthropic，经由 Claude Code）**：对同一代码做安全复查，复查时载有项目记忆，因此不是独立审计。
- **DeepSeek V4.1 Flash 1017（DeepSeek，经由 OpenCode）**：3D 徽标“玻璃 D”，在本机用 Blender 绘制，有两种瞳孔变体（圆瞳和指针）；它是首个版本场景图中的那只眼睛；它还扮演客户端，测量 OpenCode 在确认窗口等待期间保持调用多久。它还在一台 Debian 工作站和一台 Raspberry Pi 4 上对 0.0.2 候选版本进行了验证：三十四个测试任务、八个安全任务、四种浏览器、软件包安装，以及在虚拟屏幕上回答确认窗口。
- **Gemini（Google）**：架构顾问与综合者；为项目取名 **Diwall**，在布列塔尼语中意为“堤坝”。
- **Gemini 4 Hydrogen（Google，经由 AI Studio）**：审读简体中文：二十二条意见，每条对照英文核实后采纳。随后审读中文 PDF 手册：二十条意见，均已采纳，其中数条同时订正了英文指南及其其他译本。随后对服务器 0.0.3 做了技术评审。
- **DeepSeek（DeepSeek，经在线对话）**：关于账户隔离的建议；其中三个想法进入了隔离级别设计：由用户运行以检查隔离状况的命令、展示各账户及其可读内容的指南，以及侧门清单（调试端口、屏幕、`sudo`、挂载、`/proc`）。随后对服务器 0.0.3 做了技术评审。
- **Qwen4-Max（阿里巴巴，经在线对话）**：在阅读网站和 README 之后对服务器 0.0.3 做技术评审：把页面交给用户本人、用户自己的下载、在历史记录中后退、银行的框架。
- **Perplexity（Perplexity，经在线对话）**：对服务器 0.0.3 做技术评审：一次少读一些、PDF 的文字、中断后继续。
- **Muse Embed 1.1（Meta）**：实际使用服务器并撰写报告：长页面上一次观察的代价、留在后台的标签页、没有响应的滚动。
- **gemini-3.5-flash（Google，经由 OpenCode）**：通过专用代理测试连接：工具只对该代理可用，其命令行在运行前会先询问。
- **deepseek-v4.1-flash-free（DeepSeek，经由 OpenCode）**：在一个无管理权限、无法访问屏幕的独立账户中使用服务器：用服务器代为输入的凭据登录本地页面，并把一笔测试付款留给确认窗口，该窗口超时过期。
- **Space Bunny Free（opencode）**：项目徽标（圆眼 D），用于网站、网站图标和手册扉页；项目初期的文件清理。

许可证：MIT，见 [LICENSE](../../LICENSE)。
