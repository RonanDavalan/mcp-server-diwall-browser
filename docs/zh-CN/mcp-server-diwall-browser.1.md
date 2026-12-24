% MCP-SERVER-DIWALL-BROWSER(1) mcp-server-diwall-browser | 用户命令
% Ronan Davalan
% 2026-10-18

# 名称

mcp-server-diwall-browser - 一个 MCP 服务器，让语言模型在操作者自己的浏览器中拥有操作者的眼睛和双手

# 概要

**mcp-server-diwall-browser**

**mcp-server-diwall-browser-credential-create** **\--name** *NAME* **\--origin** *ORIGIN*... **\--username** *VALUE* **\--generate-password**

**mcp-server-diwall-browser-credential-import** **\--source** *FILE* **\--name** *NAME* [**\--origin** *ORIGIN*...]

**mcp-server-diwall-browser-credential-import** **\--source-dir** *DIR*

**mcp-server-diwall-browser-setup** [**check** [**\--json**]]

**mcp-server-diwall-browser-setup** **isolation** [*ACCOUNT*] [**\--port** *PORT*] [**\--json**]

**mcp-server-diwall-browser-setup** **normal** [**\--retirer** | **\--remove**] [**\--pause**]

**mcp-server-diwall-browser-setup** **create** [**\--temporary** | **\--crypt-dir** *DIR* **\--mount-dir** *DIR*] [**\--browser** *FAMILY*]

**mcp-server-diwall-browser-setup** **permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]

**mcp-server-diwall-browser-setup** **allow** *ADDRESS*

**mcp-server-diwall-browser-setup** **language** *CODE*

**mcp-server-diwall-browser-setup** {**open** | **browser** | **close**}

# 描述

## 首次使用之前

没有加密目录，服务器就不工作：它所连接的浏览器配置文件保存着操作者已登录的会话，这些内容不能以明文留在磁盘上。不存在不加密的模式。软件包安装结束时会给出一条消息，指出达到“正常”级别的两种方式：菜单条目“Diwall MCP：保护我的电脑”和 **mcp-server-diwall-browser-setup normal**（见 **安装助手**）。如果想先试用服务器，第一条由操作者在终端中运行的命令是
**mcp-server-diwall-browser-setup**：不带参数时它读取机器状态、不改变任何东西、说明“正常”级别是否已就位，并在最后给出下一条要输入的命令。

**mcp-server-diwall-browser-setup create \--temporary** 在内存中创建一个试用卷，**close**、关机或会话结束都会销毁它；网站的已登录会话、审计日志和证据也随之丢失。**mcp-server-diwall-browser-setup create** 创建一个持久卷。操作者在 **gocryptfs**(1) 的提示处输入密码，安装助手从不读取它，然后在 **mcp-server-diwall-browser-setup browser** 启动的浏览器中登录各网站。把服务器添加到 MCP 客户端之后，请重启客户端：已经打开的会话看不到新的服务器。

## 服务器

**mcp-server-diwall-browser** 是一个 Model Context Protocol（MCP）服务器。它通过 Chrome DevTools Protocol 附加到操作者已启动的 Chromium 系浏览器（Google Chrome、Chromium、Brave 或 Opera），把与操作者相同的屏幕画面和无障碍树交给 MCP 客户端运行的语言模型，并让它能够在同一个已登录的会话中操作。

该程序不接受任何选项。MCP 客户端把它作为子进程启动，并通过它的标准输入和标准输出与之通信；它不打开任何监听端口，客户端关闭其输入时它就结束。它只连接回环接口上浏览器的调试端口。它从不启动或关闭浏览器，也从不挂载或卸载加密目录。

浏览器必须运行在自己专用的配置文件上，绝不能使用操作者平常的配置文件：

    google-chrome --user-data-dir=DIR --remote-debugging-port=9222

服务器会拒绝默认配置文件（`profile_dir_is_default`），也会拒绝回环接口之外可访问的调试端口（`debug_endpoint_not_loopback`），或被另一个账户（而非它自己的账户）占用的调试端口（`debug_endpoint_other_account`）。凭据、截图、下载文件和审计日志保存在操作者打开的加密目录（gocryptfs）中；目录关闭时，服务器不写入任何内容。除 `status` 之外的每个工具都先向审计日志写一行 `started`：当它写不进去时（日志不可写、`journal/` 只读、加密目录关闭或未确认），调用会被拒绝（`journal_unavailable`），任何内容都到不了页面；此时 `status` 给出 `journal.state: unavailable` 和命令 `mcp-server-diwall-browser-setup check`。

安装程序并不会配置它。**mcp-server-diwall-browser-setup create** 写入操作者配置文件（见 *首次使用之前* 和 **操作者配置文件**）；然后把服务器接到一个 MCP 客户端；使用 Claude Code 时：

    claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser

安装、浏览器、加密目录和每个拒绝代码都在操作指南中说明（见 **文件**）。

# 工具

服务器向模型提供十七个工具。

**status**
:   哪些已配置、已打开、已附加、已允许，以及什么在阻塞。什么都没配置时它也能工作。有阻塞时，`next_command` 给出能解除它的安装子命令（配置文件缺失或无法读取、加密目录、浏览器、尚未确认的设置）。

**list_tabs**、**open_tab**、**close_tab**
:   本服务器的标签页。服务器只在自己打开的标签页中工作，从不在操作者的标签页中工作。

**navigate**
:   在它的某个标签页中加载 http 或 https 地址。来源策略未接纳的网站地址，在任何请求发出之前就被拒绝（`origin_not_allowed`）；在 `discovery` 下会先询问操作者。

**observe**
:   返回带编号标记的图像、无障碍树和元素列表。这些标记只在该次观察内有效。

**click**、**fill**、**select_option**、**press_key**、**scroll**、**handle_dialog**
:   对由标记指明的元素进行操作。敏感字段只能用凭据文件填写（带 *credential_ref* 的 **fill**），从不用文本填写；密码只能进入敏感字段。如果页面在最后一刻改变了目标，点击、按键和文字输入会被取消。接受 **confirm** 或 **prompt** 对话框需要向操作者请求确认。在向第三方发送内容的最后一次点击或回车上声明 *intent_category* `submit`，也会打开确认窗口。被拒绝的点击会在 *server.cause* 中给出原因（标签页被其他标签页遮住或窗口已最小化、页面在指针下移动了、有东西盖住了元素）；在被遮住的标签页中，**scroll** 不用滚轮移动视图，并如实说明。带 *typing* `keys` 的 **fill** 把每个字符作为一次按键发送，用于只有收到真实按键后才保存的编辑器；**fill** 和带回车的 **press_key** 上的 *at_focus* 以当前拥有焦点而没有标记的元素为目标（从不用于框架）；带 *hover* 的 **scroll** 把指针停在有标记的元素上，使页面在悬停时绘制的内容获得标记。

**wait**
:   等待页面加载、某段文字或某个元素。与 **scroll** 一样，当标签页显示操作者尚未接纳的网站时，无论等待什么都会被拒绝。

**save_evidence**
:   在加密目录中保存一张截图。

**save_page**
:   把一个页面的全部内容，或 AI Studio、Qwen 的一段对话保存到加密目录：服务器从上到下滚动页面并写出一个文件，默认 `markdown`，也可选 `html`，文字不经过模型。`region`（取值与 `observe` 相同）只保留页面的一个地标：`main` 排除网站的菜单和历史。结果给出路径、大小、轮次数以及文件是否完整（不完整时附原因和缺失字符数），从不给出文字。字段的值、隐藏文字和其他来源框架的内容永远不会写入。

**upload_file**
:   在一个确认窗口之后，把操作者投放目录（加密目录的 `depot/`）中的一个文件放进页面上的某个文件字段；窗口写明文件、大小、摘要开头、网站和表单的目的地。模型从不读取文件，也从不拿到它的路径；每次调用一个文件（`limits.upload_max_bytes` 可限制其大小）。

**hand_over**
:   把标签页交给操作者，完成属于操作者的步骤（收到的验证码、视觉挑战、同意确认）。服务器窗口给出网站和模型给出的理由；只有当操作者按下 **显示标签页** 时浏览器才会切到最前面。在操作者回应之前，所有工具都拒绝该标签页。回应为 `done`、`declined` 或 `timeout`，从不包含输入的内容。需要 `kdialog` 或 `zenity` 和一个屏幕。

每个结果都以文本和 `structuredContent` 两种形式给出，后者由该工具的输出结构定义说明。一个标签页一次只做一个操作（`gesture_in_progress`），一次只打开一个确认窗口；客户端放弃的调用不再做任何事；可能已经发出内容的点击或按键，在观察该标签页之前不会在该元素上重复执行（`gesture_already_executed`）。用代码串联工具的客户端，见操作指南第 2.2 节。

# 安装助手

**mcp-server-diwall-browser-setup** 是一个独立程序，由操作者在终端中运行。服务器从不挂载、卸载或创建任何东西；服务器的任何模块都不导入安装助手。安装助手把终端交给 **gocryptfs**(1)，从不读取、保留或传递密码。它的消息按操作者配置文件中的 *language* 键，其次按会话的区域设置；代码保持英文。不带子命令时运行 **check**。软件包安装结束时给出一条消息，使用系统语言（既非法语、德语、西班牙语也非简体中文时用英语），指出达到“正常”级别的两种方式：菜单条目“Diwall MCP：保护我的电脑”和 **mcp-server-diwall-browser-setup normal**。该消息只是说明：安装结束脚本在没有用户和屏幕的环境中运行，不打开任何东西，也不改变电脑上的任何内容。

**check** [**\--json**]
:   读取机器状态，不改变任何东西；既不需要终端也不需要密码。报告加密机制（Linux 上为 **gocryptfs**）、**fusermount3**、`/dev/fuse`；缺少某项时报告所用软件包管理器（`apt`、`dnf`、`zypper` 或 `pacman`）的安装命令；在常见位置找到的已关闭 **gocryptfs** 卷；服务器不支持的其他类型已挂载卷（LUKS、eCryptfs、EncFS、CryFS）；操作者配置文件及其卷的状态；找到的浏览器（一个都没找到时给出安装某个浏览器的命令）；交换分区是否存在（是否加密无法判定）；终端和屏幕；用一行说明“正常”级别是否已就位（账户 `diwall-mcp` 是否存在），附上建立它的命令和菜单条目；最后给出下一条命令。**\--json** 用一行打印同样的报告，级别在 `level` 之下。

**isolation** [*ACCOUNT*] [**\--port** *PORT*] [**\--json**]
:   从模型的账户运行，只读：尝试模型可能获取机密的十条途径（加密目录、浏览器配置文件、调试端口、冒充浏览器的监听者、服务器配置文件和服务单元、审计日志、确认窗口、内存、键盘和启动文件、系统管理），对每一条说明 `closed by the kernel`（由内核封闭）、`closed by the server`（由服务器封闭）、`open`（开放）、`not measurable from here`（在此处无法测量）或 `not applicable`（不适用），最后给出达到的级别。*ACCOUNT* 是服务器运行所用的账户（若存在 `diwall-mcp` 则用它，否则用当前账户）。它不写任何东西、不要求密码、不启动 **sudo**。

**normal** [**\--retirer** | **\--remove**] [**\--pause**]
:   从一台初始状态的电脑建立“正常”级别，或将其撤销。它需要终端、一个管理员账户和 Debian、Ubuntu 或其衍生系统；它用三行说明您当前的级别、目标级别以及日常会有什么变化，列出它将创建的东西（账户 `diwall-mcp`、它的加密目录、该账户对您屏幕的访问权、通往服务器的桥接、对其他所有账户关闭调试端口的规则、它的浏览器），征求您的同意，然后执行八个先行告知的步骤，最后给出 **isolation** 的报告和要交给 MCP 客户端的那一行。**sudo** 和 **gocryptfs** 自行要求各自的密码；该命令不读取、不保留、不传递任何密码。再次运行时从中断处继续。**\--retirer** 在您输入它给出的一个词之后，准确撤销它所做的一切，加密目录会被删除。**\--pause** 在结束时等待按回车。消息语言按配置文件，其次按系统（英语、法语、德语、西班牙语、简体中文），该命令还会把您会话的语言写入专用账户的配置文件。菜单条目“Diwall MCP：保护我的电脑”运行的就是它。

**create** [**\--temporary**]
:   创建一个卷、权限为 700 的服务器目录和操作者配置文件；配置文件只在确认卷已挂载后写入，写入全新安装的设置（任何网站、无确认窗口、无上限：见操作者配置文件）。**\--temporary** 在 `$XDG_RUNTIME_DIR` 下创建卷，该目录必须位于内存中，否则拒绝。不带该选项时卷为 `~/Vaults/Main.enc`，打开在 `~/Vaults/Main`。在不支持 AES 指令的处理器上，卷以 **gocryptfs** 的 `-xchacha` 选项创建。

**create** **\--crypt-dir** *DIR* **\--mount-dir** *DIR* [**\--browser** *FAMILY*]
:   同上，使用其他绝对路径。已包含 **gocryptfs** 卷的 *DIR* 只打开，不重新初始化。*FAMILY* 为 `chrome`、`chromium`、`brave` 或 `opera`；默认取找到的第一个。卷处于打开状态、已关闭但存在、或无法读取的配置文件永远不会被替换；卷已消失或不是 **gocryptfs** 的配置文件，其卷路径会被替换，网站列表保留。

**open**
:   打开操作者配置文件中的卷。

**browser**
:   用打开的卷中保存的配置文件启动浏览器，与终端分离，带 `--user-data-dir` 和 `--remote-debugging-port`。卷未打开时拒绝；如果配置目录带有所声明系列之外另一款产品的标志（例如声明为 `chromium` 的目录中存在 Opera 的 `Local State`），也会拒绝（`profile_dir_of_another_browser`）。它不需要终端、不读取密码，因此拥有 shell 的模型可以自行启动它。随后它等待调试端口（十秒，Google Chrome 新配置文件为四十秒），并说明端口应答或可能不应答的原因：新配置文件的 Google Chrome 会先显示使用条款，在操作者接受之前端口保持关闭，服务器绝不代替操作者接受。浏览器以 `--password-store=basic` 启动。输出最后给出剩下的两个步骤。

**close**
:   停止浏览器，等它结束，然后用 `fusermount3 -u` 卸载，从不使用延迟卸载；对于 Opera，它还会停止 Opera 退出时启动的更新辅助程序。试用卷会被销毁。

**permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]
:   用平实的语言说明当前生效的权限设置，并进行设置。不带选项时，在终端中它提供三个选择：`Free`（自由）、`Ask me before acting`（操作前询问我）和 `Read only`（只读），先用于所有网站，再逐个网站选择，或“与其余相同”；它把配置文件复制为 `profile.json.bak-<date>`，以替换方式写入，并再次说明哪些操作将不经窗口通过。`Free` 写入的内容与全新安装相同，包括知情确认。**\--show** 什么都不写，也不需要终端。**\--mode** *MODE*（`manual`、`read_only` 或 `dont_ask`）直接收紧，不提问。唯一能在没有终端时放宽任何内容的形式是 **\--site** *ORIGIN* **\--mode** `accept_submits` 或 `session`，针对一个确切来源：它先把配置文件复制为 `profile.json.bak-<date>`，再写入该网站的规则，不写知情确认（在操作者接受第一个相关操作弹出的窗口之前，服务器保持 `manual`），并拒绝 `bypass`、`"*"`、通配符、多个网站，以及会让付款、删除或机密变更不经窗口通过的配置文件（`site_not_exact`、`one_site_only`、`red_list_open`）。**\--example** **account-that-matters** 在终端中询问要放行的网站，用每项一句话说明变化，当操作者输入它要求的词时复制并写入配置文件：只含这些网站，每次发送、页面提问、文件、付款、删除和机密变更之前都有一个两个回答的窗口，且没有 `limits` 块，因此每个上限回到未写它的配置的取值（`no_terminal`、`example_no_site`）。

**allow** *ADDRESS*
:   向操作者配置文件的 `allowed_origins` 添加一个网站，用于 `strict` 或 `discovery` 的配置文件，无需编辑 JSON。完整地址会截取为其来源，已列出的网站不会写两次，子域通配符、用户名或 `http`、`https` 以外的协议会被拒绝（`invalid_origin`）。它需要终端（否则为 `no_terminal`），不改写配置文件的其他内容，来源策略保持原样；服务器在下一次调用时读取该网站。

**language** *CODE*
:   写入操作者配置文件的 *language* 键（`auto`、`en`、`fr`、`de`、`es` 或 `zh`），即安装助手、服务器拒绝信息、保存页面中的标记以及 **mcp-server-diwall-browser-credential-create** 帮助所用的语言。再次设置同一语言时不改写配置文件；文件以 600 权限原子替换，服务器在下一次调用时读取。

**create**、**open**、**close** 和 **allow** 在没有终端时以 `no_terminal` 拒绝，不带选项的 **permissions** 也是如此。一次拒绝是错误输出上的一行 `refused CODE: message`；各代码见操作指南。

# 操作者配置文件

服务器在每次调用时读取操作者配置文件，因此改动无需重启即可生效。它是一个 JSON 文件，位于 `$XDG_CONFIG_HOME/mcp-server-diwall-browser/profile.json`，未设置 `XDG_CONFIG_HOME` 时位于 `~/.config/mcp-server-diwall-browser/profile.json`，或位于变量 `MCP_DIWALL_BROWSER_PROFILE` 指定的绝对路径。文件权限为 600，所在目录为 700；否则服务器拒绝（`profile_invalid`）。该文件不含任何机密。本版本不认识的键同样会被拒绝，绝不忽略：提示信息给出该键及其位置、服务器版本、该键可能来自更新版本，以及命令 **mcp-server-diwall-browser-setup check**，它打印本版本读取的完整结构定义。

`schema_version`
:   始终为 `1`。

`secrets_dir`
:   加密目录打开的位置（绝对路径）。

`secrets_crypt_dir`
:   磁盘上的加密目录（可选）。

`allowed_origins`
:   服务器读取、操作和访问的网站：来源，或诸如 `https://*.example.invalid` 的子域通配符。在 `strict` 策略下，不打开其他任何地址，其他页面只返回其来源。

`origin_policy`
:   `strict`（配置文件缺该键时即如此；全新安装写入 `open`）、`discovery`（操作者对列表中没有的每个来源回答一个窗口：`Do not allow`、`This time only`、`While the browser is open` 或 `Always`）或 `open`（所有公网网站；本地地址和名称仍以列表为准，除非 `open_local` 为 `true`；浏览器的调试端口仍被拒绝）。`check_destinations`（缺省为 `true`）：页面向列表外网站发起的写请求会要求窗口；设为 `false` 时，您的决定针对标签页的网站。在 `discovery` 下，窗口出现在模型访问某地址之前，拒绝在整个会话内有效。其他任何值都会被拒绝。

`confirm_each_change`
:   `allowed_origins` 中每次改动都需要确认的来源。

`local_model_origins`、`declarations`
:   操作者的声明，由 **status** 显示，不用于其他任何用途。

`browser`
:   `family`（`chrome`、`chromium`、`brave` 或 `opera`）、`profile_dir`（专用配置文件的 `--user-data-dir`）和 `debug_port`（1024 到 65535，默认 9222）。

`limits`
:   `min_action_delay_ms`（默认 250）、 `max_actions_per_session`（1000）、 `max_pages_per_session`（200）和 `max_unprompted_per_hour`（30：滑动一小时内除 `edit` 之外不经窗口通过的操作数）；括号中的值在缺少该键时适用，`0` 表示无上限，全新安装对三者都写入 `0`。达到某个上限时，`server.error.limit_key` 给出需要调高的键；调高后在下一次调用时生效。 其余对大小、数量、时长或宽度的限制也都是 `limits` 的键：全新安装不限制大小和数量，只保留少数保护；操作者指南第 5 节列出全部。

`upload_dir`
:   **upload_file** 可发送文件的投放目录：加密目录内的绝对路径，默认是服务器目录下的 `depot/`（可选）。

`label`
:   配置文件的名称，小写字母、数字或 `-`，出现在每个窗口标题末尾以及拒绝信息和 **status** 中（可选）。

`permissions`
:   `mode`：服务器对检测到的操作如何处理：`read_only`、`manual`（缺省值；全新安装写入 `bypass`）、`accept_submits`、`session`、`dont_ask` 或 `bypass`；`rules`：若干规则，让某个网站使用自己的模式（`origins`，然后是 `mode`，或类别列表 `allow`、`ask`、`ask_once` 和 `deny`）；去掉窗口的设置只有在操作者知情确认之后才生效（指南第 5 节），除非 `require_ack` 为 `false`（全新安装即如此写入）；`wait_s`：确认窗口等待时间，0 到 86400 秒（默认 0：一直等到操作者回答）；`notify_command`：窗口打开时启动的程序，写成列表且第一项为绝对路径（可选）。该程序必须属于操作者或 root，程序及其目录都不得允许组或其他用户写入。

试图配置锁定操作（付款、删除）的键会被拒绝：什么被锁定只由代码决定。完整示例见操作指南。

# 确认

窗口只在权限设置要求询问的操作上打开：没有 `permissions` 键的配置文件、`Ask me before acting` 或某条规则。全新安装不询问任何事。

在付款、不可撤销删除或机密变更之前，在模型声明的发送（`submit`）之前，在 **upload_file** 发送的每个文件之前，以及在 `confirm_each_change` 某个来源上的每次改动之前，服务器用 **kdialog** 或 **zenity** 打开一个标题为 `Diwall MCP` 加类别（以及配置文件 `label`）的窗口。第一行写明助手想在哪个网站上操作。回答选项为 `Do not allow`（不允许，默认：回车、Escape、关闭窗口；`confirmation_denied`）、`This time only`（仅这一次）、`While the browser is open`（浏览器打开期间：该网站上的一切操作都不再弹窗，直到浏览器或服务器停止）和 `Always`（始终：服务器先备份配置文件，再写入该网站的规则 `{"origins": ["…"], "always": true}`；模型调用的任何工具都不会写它）。当某条规则的 `ask` 列表或 `confirm_each_change` 要求保留窗口、达到每小时上限、设置仍在等待知情确认，以及使用客户端自己的表单时，只提供前两个回答。窗口一直等到操作者回答，或在配置文件设置了 `permissions.wait_s` 时等待相应秒数（`confirmation_expired`）；客户端放弃的调用会关闭它。某种模式或规则可以让一个操作不经窗口通过，或不经窗口拒绝（`permission_denied`）；各模式见操作指南。窗口打开时启动 `permissions.notify_command`，带 `DIWALL_MCP_LABEL`、`DIWALL_MCP_ORIGIN`、`DIWALL_MCP_CATEGORY` 和 `DIWALL_MCP_WAIT_S`。服务器环境中需要有显示器（`DISPLAY` 或 `WAYLAND_DISPLAY`）；**status** 在 `confirmation_channel` 中报告该通道。

此外，从点击、按键、选择选项或回答对话框之前的瞬间起，直到页面静默半秒之后（最长三秒），服务器扣住发出写入的请求（除 **GET**、**HEAD** 和 **OPTIONS** 以外的任何方法、信标请求、以 POST 提交的表单）：无论模型是否声明，它们都作为一次声明的发送（`submit`）接受该操作的一次决定；操作者拒绝时，它们在浏览器端失败。写往 `allowed_origins` 之外来源的请求在任何模式下都会弹出窗口，包括 `bypass`（`The page also sends information to: …`，给出主机名；操作者对某网站回答过 `While the browser is open` 或 `Always` 时，以及 `check_destinations` 为 `false` 时除外）。结果和审计日志带有 `write_detected`、`write_to_unlisted_origin` 和 `declared_category_contradicted`，以及给出写入去向的 `destinations`（`unlisted`、`listed`、`more`：仅来源，最多四个，其余计数），**status** 的 `permissions.last_request` 下也有。**GET** 请求不被扣住，只做读取的 **POST** 请求（页面声明并发往自身来源的 GraphQL 查询，设为 `read_only` 的网站除外）也不被扣住；**fill**、**scroll** 和 **wait** 同样不被扣住。操作结果说明它是否到达页面（`executed`），到达时还说明什么离开了浏览器（`effect`：`sent`、`not_sent`、`partial`、`unknown` 或 `none_seen`）以及网站的应答（`answer`：`answered`、`rejected`、`failed` 或 `none_seen`）；`write_detail` 每一行末尾是其请求的状态：`sent`、`failed` 或 `interrupted`，看到时附应答状态码。service worker 自己发出的写请求既扣不住也看不到；经 WebSocket 或 shared worker 发出的内容不被扣住，此时 `effect` 说 `unknown`。

# 凭据导入

**mcp-server-diwall-browser-credential-import** 在自身进程内把保存在已打开加密目录中的另一种格式的凭据文件转换为服务器可读取的文件，不显示任何值。请您自己在自己的 shell 中、在加密目录打开时运行。

**\--source** *FILE*
:   加密目录下旧文件的绝对路径。除非给出 **\--source-dir**，否则与 **\--name** 一起必需。

**\--name** *NAME*
:   新文件的标签，成为 `credentials/` 目录中的 `NAME.json`。

**\--origin** *ORIGIN*
:   完整来源（`https://host`，非默认端口时带端口）。可重复。不给出时，旧文件中的每个主机变为 `https://host`。

**\--source-dir** *DIR*
:   旧文件目录的绝对路径；依次转换每个以 `.json` 结尾的文件。与上面三个选项互斥。

它在标准输出上为每个文件打印一行 JSON。只带过用户名和密码；第二重验证因素不带过。它不覆盖任何内容，也不删除任何内容。

# 凭据创建

**mcp-server-diwall-browser-credential-create** 在自身进程内写出一个由它生成密码的凭据文件，任何地方都不显示该密码。请您自己在自己的 shell 中、在加密目录打开时运行。

**\--name** *NAME*
:   新文件的标签，成为 `credentials/` 目录中的 `NAME.json`。已被占用的名称会被拒绝。

**\--origin** *ORIGIN*
:   完整且确切的来源（`https://host`，非默认端口时带端口，不带路径）。必需；可重复。

**\--username** *VALUE*
:   账户的用户名。

**\--generate-password**
:   必需。生成一个 32 字符的密码。密码从不在命令行上给出。

**\--help**
:   打印用法并以 0 退出。

它在标准输出上打印 `created: NAME`，不建立任何连接，并以 600 权限写出文件。

# 环境变量

`MCP_DIWALL_BROWSER_PROFILE`
:   操作者配置文件的绝对路径，替代标准位置。

`XDG_RUNTIME_DIR`
:   安装助手存放试用卷的位置：内存，关机时销毁。

`XDG_CONFIG_HOME`
:   操作者配置文件标准位置的基目录。

`DISPLAY`、`WAYLAND_DISPLAY`
:   确认窗口打开所在的显示器。

# 软件包

服务器以原生软件包发布，从存放下载文件的目录安装：

Debian 12、13、14，Ubuntu 24.04 和 26.04
:   `sudo apt install ./mcp-server-diwall-browser_0.0.4-1_all.deb`

Fedora 44
:   `sudo dnf install ./mcp-server-diwall-browser-0.0.4-1.fc44.noarch.rpm`

openSUSE Leap 16.0
:   `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.4-1.leap160.noarch.rpm`

Arch Linux
:   `sudo pacman -U ./mcp-server-diwall-browser-0.0.4-1-any.pkg.tar.zst`

本版本的软件包已在带桌面的虚拟机中安装并试用过：Debian 12、13、14，Fedora 44，openSUSE Leap 16.0 和 Arch Linux；另外也在 Raspberry Pi 4（64 位 ARM，Debian 13）上试用过。在 Ubuntu 24.04 和 26.04 上，安装和卸载在容器中检查。不支持 Ubuntu 22.04：它的 Python 版本低于 3.11。

# 文件

`/usr/bin/mcp-server-diwall-browser`、 `/usr/bin/mcp-server-diwall-browser-credential-create`、 `/usr/bin/mcp-server-diwall-browser-credential-import`、 `/usr/bin/mcp-server-diwall-browser-setup`
:   四个命令。

`/usr/lib/mcp-server-diwall-browser`
:   程序及其 Python 虚拟环境，由软件包在安装时创建，该步骤需要网络连接。

`/usr/share/doc/mcp-server-diwall-browser/examples/`
:   完整的示例配置文件：自由、与 0.0.2 版本相同、与 0.0.1 版本相同，以及用于出错会付出代价的账户。

`/usr/share/doc/mcp-server-diwall-browser/OPERATOR_GUIDE.md`
:   操作指南：安装、浏览器、加密目录、配置文件、凭据和拒绝代码。

`~/.config/mcp-server-diwall-browser/profile.json`
:   操作者配置文件。

*secrets_dir*`/mcp-server-diwall-browser/`
:   服务器只在打开的加密目录中写入：`credentials/`、 `browser-profile/`、 `journal/operations.jsonl`、 `evidence/`、 `downloads/` 和 `run/tabs.json`。它还在那里创建 `depot/`：您把 **upload_file** 可发送的文件放进去。

# 退出状态

MCP 客户端关闭输入时，**mcp-server-diwall-browser** 以 0 退出。工具的拒绝是返回给客户端、带代码的结果，不是退出状态。

**mcp-server-diwall-browser-credential-create** 在文件写出时以 0 退出，否则在错误输出上打印一行 `error: CODE` 后以 1 退出。

**mcp-server-diwall-browser-credential-import** 在所有文件都转换成功时以 0 退出，否则在错误输出上打印一行 `error: CODE` 后以 1 退出。

**mcp-server-diwall-browser-setup** 命令完成时以 0 退出；拒绝时以 1 退出，并在错误输出上打印一行 `refused CODE: message`；无法理解命令行时以 2 退出。

# 另见

**gocryptfs**(1)、**fusermount3**(1)、**kdialog**(1)、**zenity**(1)

项目：<https://github.com/RonanDavalan/mcp-server-diwall-browser> 和 <https://mcp-diwall.davalan.fr>

# 作者

Ronan Davalan。其他贡献者列于 `CONTRIBUTORS.md`。
