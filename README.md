# 墨影 · 读小说，直接出图

输书名搜书 → 在内置阅读器里读 → 划选一段 → 右边立刻生成提示词并出图。一个界面做完，不切页面。
纯 Python 标准库，零第三方依赖，Windows 双击 run.bat 就能用。

## 一、它做什么

1. **找书**：输书名搜索（カクヨム / 搜狗 / 百度 / 笔趣阁），也可以直接粘目录页地址，或用「粘贴文本」读自己的稿子。
2. **读**：整本按章存在本地，阅读器翻章、选段，正文是衬线排版。
3. **识题材**：读完第一章就判定这是仙侠还是都市还是日轻，自动挑画风——仙侠走国风、都市走摄影、日轻走动画。
4. **写提示词**：划选即编译成「主体 + 动作 + 表情 + 环境 + 光线 + 景别 + 镜头 + 画风锚 + 质量词」，可改。
5. **出图**：右侧面板直接生成，图按时间排在下面；本机 ComfyUI（Krea 2 Turbo）或 OpenAI / SD WebUI。
6. **大范围抓取**：前 N 章 / 全本 / 断点续抓，每 10 章落盘，随时停。

## 二、启动

双击 run.bat，或命令行：

    cd novel-image-studio
    python server.py --port 8760

浏览器打开 http://127.0.0.1:8760

前提：ComfyUI 已在 http://127.0.0.1:8188 运行（默认配置）。不装 ComfyUI 也能用——
在「设置 → 生图引擎」里切成 OpenAI 图像接口或 SD WebUI 即可，读文和分镜照样工作。

## 三、目录

    novel-image-studio/
      server.py             HTTP 服务 + 生图任务队列 + 抓取任务队列
      core/
        novel.py            文本清洗、分镜切分、要素抽取
        promptgen.py        规则引擎：要素 → 提示词
        llm.py              OpenAI 兼容接口：模型读文写提示词
        comfy.py            ComfyUI 客户端 + Krea 2 工作流
        backends.py         生图后端分发
        styles.py           9 种画风、9 种画幅、光影/镜头词表
        settings.py         配置读写
        store.py            画廊与项目持久化
        scraper.py          网页抓取：编码识别、正文抽取、目录、分页合并、重试、代理
        books.py            书库：章节落盘、书架索引、TXT 导入
        search.py           书名搜索：カクヨム / 搜狗 / 百度 / 笔趣阁，按「像书页」过滤
        genre.py            题材识别：13 类词表 + 权重 → 推荐画风
        adapters/           站点适配器：kakuyomu / royalroad / syosetu / webnovel / ao3 / novelbin / readnovelfull
          _util.py          适配器共用：去标签、按深度取 div
      web/                  前端（原生 JS，无构建）
      data/                 配置、项目、画廊索引
        books/              书库：index.json + <id>.json
      output/               出图（按日期分目录）
      docs/                 截图与说明

## 四、两种读文引擎

| 引擎 | 说明 | 需要 Key |
| --- | --- | --- |
| 本地规则引擎 | 正则 + 词表抽取，离线可用，稳定 | 否 |
| 大模型 | 真正读懂情节，分镜更准、提示词更丰富 | 是 |

设置里填 Base URL + Key + 模型即可，兼容 OpenAI / DeepSeek / 通义千问 / Ollama。
模型失败会自动回退到本地规则引擎，不会卡住流程。

## 五、找书与抓取

界面是固定的三栏：左边找书与书架，中间读，右边生图。三栏互不遮挡，读书和出图在同一个页面完成。

### 输书名就抓

1. 左栏输入书名，点「找书」（回车也行）。
2. 结果按来源标注：カクヨム、搜狗、百度、笔趣阁；只保留「像书页」的地址（/book/、/books_、/works/、/nXXXXxx/ 之类）。
3. 点一条结果，直接按「前 10 章」抓取，抓完自动打开第一章。

搜不到时把该书的目录页地址粘进同一个输入框，回车就是直接抓。海外结果要先在「设置 → 抓取」里选好联网方式。

### 抓一本

| 字段 | 说明 |
| --- | --- |
| 地址 | 小说目录页，或任意一章的正文页；要带 http:// 或 https:// |
| 模式 | 前 N 章 / 全本；全本会尽量把目录翻完 |
| 章数 | 前 N 章模式下生效，默认 10 |
| 间隔 | 两章之间停几秒，默认 0.8；站点限流就调大 |

抓取在后台线程跑，前端 1.5 秒拉一次进度（done/total、已落盘章数、当前章名），
不占生图队列，抓的时候照样能出图；完成后自动入库并打开第一章。

### 三种规模

| 场景 | 怎么用 |
| --- | --- |
| 先试水 | 模式选「前 N 章」，章数 3，确认能抓到正文 |
| 看完一本 | 模式选「全本」；目录不足 40 章时自动翻目录页（index_2.html、?page=2、page/2、_2.html） |
| 大书分批 | 先抓 50 章，之后对同一本书点「补抓更多」，已存在的章节按 URL 跳过，只补新的 |

全本模式下每抓 10 章（含第 1 章）就把已抓内容合并落盘一次：2000 章的书中途断网、关窗口，
已抓的不会丢，下次「补抓更多」从断点继续。抓的过程中状态旁边会出现「停止」，点了就停在当前章，已抓的照样入库。

### 海外小说与代理

海外站点（Royal Road、Webnovel、AO3、小説家になろう……）在国内网络下多半直连不通，
表现是 HTTP 403 或连接超时。做法是先在「设置 → 抓取」里填代理：

| 字段 | 说明 |
| --- | --- |
| 联网方式 | 跟随系统代理（开了 VPN 用这个）/ 直连 / 自定义代理 |
| 代理地址 | 自定义时填，形如 http://127.0.0.1:7890 （Clash / v2rayN 的 HTTP 端口） |
| 超时 | 单次请求超时，默认 25 秒；海外站点建议 30 |
| 重试次数 | 网络类错误重试，0.8s / 1.6s / 3.2s 退避；403、404 不重试 |
| 默认间隔 | 批量抓取时每章之间的停顿 |
| 全本上限 | 全本模式最多抓多少章，防止误点抓到几千章 |

填完点「测试连通」，输入框里默认是 https://www.royalroad.com/ ，返回「通 · 1234ms · HTTP 200」就说明代理生效。

已有专门适配器的站点（适配器只负责目录与正文，坏了自动回退通用解析）：

| 站点 | 入口 | 说明 |
| --- | --- | --- |
| カクヨム kakuyomu.jp | /works/&lt;id&gt; | 日文，已实测：38 话目录，正文取 widget-episodeBody |
| Royal Road | /fiction/&lt;id&gt;/&lt;slug&gt; | 英文，章节链接 /chapter/&lt;cid&gt;/&lt;slug&gt; |
| 小説家になろう syosetu.com | /nXXXXxx/ | 日文，正文取 #novel_honbun |
| Webnovel | /book/&lt;id&gt; | 英文，章节 /book/&lt;id&gt;/&lt;cid&gt; |
| AO3 | /works/&lt;id&gt; | 英文，正文取 #chapters .userstuff |
| NovelBin | /book/&lt;slug&gt; | 英文，章节 /book/&lt;slug&gt;/chapter-&lt;n&gt; |
| ReadNovelFull | /&lt;slug&gt;.html | 英文，章节 /&lt;slug&gt;/chapter-&lt;n&gt;.html |
| 其他站点 | 任意目录页 | 走通用解析：按容器与段落密度取正文，英文/日文同样适用 |

除 kakuyomu 是联网实测的，其余站点在这台机器上被 Cloudflare 挡住，只能按公开结构写并用离线 fixture 验证；
配上能通海外网络的代理后再点一次「测试连通」就能确认是否可用。

![抓取设置](docs/settings-fetch.png)

### 支持什么页面

- **目录页**：页面里至少有 3 个章节链接，直接按目录顺序抓。
- **章节页**：先找「目录 / 返回目录」链接回目录页；找不到就顺「下一章」逐页往下走，章节标题取每页的 h1~h3。
- **章节内分页**：自动跟「下一页」合并，最多再合并 4 页；下一页标题必须还是同一章，否则停止合并。

解析分五层：

1. **编码**：先读页面声明的 charset，再依次试 utf-8 / gb18030 / big5；按字符数减替换符惩罚打分，取最高的。
2. **正文容器**：扫 id/class 含 content / chapter / read / article / episode / prose 的元素，
   按「非空白字符数（中日文 ×2）扣掉链接占比」打分，取最精确的那个；不足 120 字时退回按 <p> 段落密度取。
   打分与字数都是语言无关的，英文、日文站点不会因为「没有中文」被判成空。
3. **站点适配器**：core/adapters/ 下按域名分派，覆盖目录结构与正文容器；抛异常时自动回退第 2 层，原因写进 adapter_error。
4. **站点钩子**：xbiquge 系把正文切段 base64 后 document.writeln 出来，先还原成 HTML，再交给同一套解析。
5. **清洗**：去掉 60 字以内的广告与导航行（含「笔趣阁 / 最新章节 / www. / 上一章 / 加入书签」等）、纯链接行、重复行、开头重复的标题行；目录按章节号升序（认出 70% 以上的章节号才重排）。

### 抓不到时

| 现象 | 先看这里 |
| --- | --- |
| 连接失败 | 地址是否带协议；站点是否要登录或已换域名；浏览器能打开不等于 urllib 能取 |
| HTTP 403 | 站点在 Cloudflare 后面。设置 → 抓取里填代理，再点「测试连通」；仍旧 403 说明该站要浏览器指纹，换镜像站 |
| 抓回来是空的，或只剩导航 | 换成该章的独立正文页；或把章数调到 3，先看单章能不能成 |
| 英文站抓回来是空的 | 旧版本按中文字符数判定正文；现在按非空白字符数，升级后重启服务即可 |
| 正文乱码 | 页面没声明 charset；抓取会依次试三种编码，仍乱说明正文是图片字或 JS 拼出来的 |
| 只抓到前几章 | 目录本身是分页的（第 2 页目录）；改从靠后的章节页入口抓 |
| 某几章是空的 | 单章失败不影响整本，任务照常完成；失败原因记在这本书 JSON 的 errors 数组里 |

抓取只取正文，不下载图片，也不执行页面 JS。必须 JS 渲染才出正文的站点，用下面的 TXT 导入。

### 导入本地 TXT

点「导入本地 TXT」选文件。前端按 utf-8 严格解码，失败退 gb18030，再失败按 utf-8 替换解码；把文本 POST 给后端。

后端切章：整行只有「第 X 章 / 节 / 回 / 卷 / 集」或「序章 / 楔子」（后面可带章节名）才算一章；认出的章节标记少于两个时，按 3000 字一段切。正文不足 50 字直接拒收。

### 存在哪

    data/books/index.json     书架索引：id、书名、作者、来源、章数、字数、创建与更新时间
    data/books/<id>.json      整本书：元信息 + 每章 {index, title, url, chars, text}

一本书一个文件：删书 = 删文件并从索引摘掉；备份 = 拷整个 data/books/。

## 六、阅读、划选、出图

| 操作 | 位置 | 行为 |
| --- | --- | --- |
| 开书 | 左栏书架点一本 | 读第 1 章，顶部下拉列出全部章节 |
| 换章 | 顶部下拉 / 上一章 / 下一章 | 正文底部还有一组翻页按钮 |
| 划选 | 正文里用鼠标划一段 | 右栏立刻出现选中的字，并同时写好了提示词（8 字以上触发） |
| 改画风 | 右栏「画风」 | 默认「自动（按题材）」，可随时改成 9 种之一，改完提示词自动重写 |
| 出图 | 右栏「生成这张」 | 图出现在右下，按时间排列；Ctrl+Enter 也能触发 |
| 粘贴文本 | 顶部「粘贴文本」 | 没有书时读自己的稿子；在文本框里划选同样会触发右栏 |

划选后不用点任何「送过去」的按钮：右栏的选中文字卡片、提示词、生成按钮是同一套数据。
提示词可以直接改，改完再点生成；同一个选中段落想换画风，改「画风」下拉即可，提示词会跟着重写。

### 题材 → 画风

第一章载入后自动判定题材，右栏会写「题材判定：仙侠 · 置信 82% · 自动画风 国风工笔」。

| 题材 | 自动画风 | 题材 | 自动画风 |
| --- | --- | --- | --- |
| 仙侠 / 武侠 | 国风工笔 | 悬疑 / 恐怖 | 暗黑史诗 |
| 玄幻 | 电影剧照 | 科幻 | 赛博朋克 |
| 都市 / 言情 | 纪实摄影 | 历史 | 古典油画 |
| 游戏 / 校园 / 同人 | 日系动画 | 日文轻小说 | 日系动画（按假名占比识别） |
| 通用 | 电影剧照 | | |

判定是本地词表加权：强特征词 1.6 分、常规 1.0、弱 0.6，书名命中 ×3，同一个词正文里最多计 6 次，
低于 2 分回落到「通用」。不联网、不调模型，0.1 秒内出结果。

书架上每本书显示 作者 · 章数 · 字数；✕ 是删书，会连本地正文一起删。

![工作台](docs/workspace.png)

## 七、ComfyUI 工作流

内置 Krea 2 流程（UNETLoader + CLIPLoader[krea2] + qwen_image_vae + EmptySD3LatentImage + KSampler）：

    UNET    krea2_turbo-int4_convrot.safetensors   (8 步 / CFG 1)
    CLIP    qwen3vl_4b_fp8_scaled.safetensors      (type=krea2)
    VAE     qwen_image_vae.safetensors
    Latent  EmptySD3LatentImage                    (16 通道)

换模型只改设置里的模型名；RAW 版会自动切到 28 步 / CFG 4。
想用自己搭的工作流：在设置的「自定义工作流」里贴 API 格式 JSON，支持占位符
{{prompt}} {{negative}} {{width}} {{height}} {{seed}} {{steps}} {{cfg}}。

## 八、画幅

1:1 1024 · 4:3 1152×896 · 3:2 1216×832 · 16:9 1344×768 · 4:5 896×1120 ·
3:4 896×1152 · 2:3 832×1216 · 9:16 768×1344 · 2.35:1 1344×576

## 九、接口

接口默认返回 JSON，带 ok 字段；出错时 ok = false，error 是中文原因（/api/export 例外，直接回 Markdown 附件）。

### 创作台

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| GET | /api/state | 配置、画风、画廊、引擎状态 |
| GET | /api/search?q= | 书名搜索，返回 [{title, author, url, source, lang, desc}] |
| POST | /api/genre | 传 {title, text}，返回题材与推荐画风 |
| POST | /api/analyze | 文本 → 分镜 + 提示词 |
| POST | /api/generate | 提交生图任务（可批量） |
| GET | /api/job/{id} | 任务进度与结果 |
| POST | /api/characters | 抽取角色名 |
| POST | /api/settings | 保存配置 |
| POST | /api/settings/reset | 恢复默认配置 |
| POST | /api/test/llm | 测大模型连通 |
| POST | /api/test/comfy | 强制重测 ComfyUI |
| GET | /api/health/comfy | ComfyUI 健康状态 |
| POST | /api/export | 导出分镜 Markdown |
| GET | /api/projects | 项目列表 |
| POST | /api/project/save | 保存项目 |
| GET | /api/projects/{id} | 读单个项目 |
| DELETE | /api/projects/{id} | 删项目 |
| GET | /api/gallery | 画廊列表 |
| DELETE | /api/gallery/{id} | 删一张图 |

### 书库与抓取

| 方法 | 路径 | 作用 |
| --- | --- | --- |
| POST | /api/fetch/preview | 试抓：解析标题、作者、目录，不入库 |
| POST | /api/fetch/start | 提交抓取任务 |
| GET | /api/fetch/job/{id} | 抓取进度 |
| GET | /api/books | 书架列表 |
| GET | /api/books/{id} | 书目 + 章节标题；?full=1 时带正文 |
| GET | /api/books/{id}/ch/{n} | 单章正文 |
| DELETE | /api/books/{id} | 删书（连正文） |
| POST | /api/books/import | 导入 TXT |

返回结构：

    POST /api/fetch/preview    {url}                 → {kind, title, author, chapters[], chapter_count}
    POST /api/fetch/start      {url, mode, limit, start, delay, bookId?} → {jobId}
                               mode=count 抓前 limit 章；mode=all 抓全本；start 从第几章开始；
                               带 bookId 则并进已有书（按 URL 去重，可用来断点续抓）
    GET  /api/fetch/job/{id}                         → {job:{status, done, total, saved, current, title, bookId, mode, error, elapsed}}
    POST /api/test/net         {url, proxy?}         → {ok, ms, status, title}（测代理是否通）
    GET  /api/books                                  → {items:[{id, title, author, source, origin, chapters, chars, created, updated}]}
    GET  /api/books/{id}                             → {book:{title, author, chars, chapterCount, chapters:[{index, title, chars}]}}
    GET  /api/books/{id}?full=1                      → 同上，章节多一个 text
    GET  /api/books/{id}/ch/{n}                      → {chapter:{index, title, text, chars, total, prev, next}}
    DELETE /api/books/{id}                           → {ok}
    POST /api/books/import     {name, text}          → {book:{id, title, chapters, chars}}

preview 的 kind 为 index（3 章及以上）或 chapter（单章）；job.status 取 queued / running / done / error。

## 十、出图慢/失败排查

1. 设置 → 生图引擎 → 检测引擎，确认 ComfyUI 在线、模型在列；
2. 显存不足时先把模型换成 int4；
3. 首张图要加载模型，20~40 秒属正常，之后每张 10~25 秒；
4. 报「节点报错」说明模型/编码器/VAE 名字对不上，按 ComfyUI 的 /object_info 实际文件名填。


## 十一、设计取舍

- **为什么默认本地规则引擎**：不填 Key 也能用，断网也能用；分镜质量靠词表与镜头语法保证下限，
  需要真正读懂复杂情节时再切大模型。
- **为什么分镜是「一镜一瞬间」**：文生图一次只能画一个时刻，一镜多事件必然糊成一锅。
- **为什么提示词必须能被编辑**：模型给的是初稿，人对自己的小说最清楚，改完再出图是更快的路径。
- **为什么角色定妆表是纯文本**：不绑定任何 LoRA 或参考图机制，换后端、换模型都还能用。
- **为什么抓取不绑站点**：三层兜底（容器识别 → 站点钩子 → 段落密度），站点改版时先坏的是版式，
  不是流程；真抓不动还能导入 TXT。
- **为什么书库是 JSON 文件而不是数据库**：一本书一个文件，删书即删文件，备份即拷目录；
  列表接口不返回正文，阅读器一次只拉一章，几千章也不会把页面拖死。
- **为什么正文判定要语言无关**：先按中文字符打分的话，英文站整页会被判成「没有正文」；
  改成非空白字符数、中日文加权之后，同一套解析能吃中文、英文、日文三种站。
- **为什么适配器只覆盖目录与正文**：站点差异主要在「章节链接长什么样」和「正文放在哪个 div」，
  清洗、分页、编码这些不该每个站点重写一遍；适配器抛异常就回退通用解析，单站改版不会拖垮整条链路。
- **为什么抓取要代理而不是内置绕行**：站点反爬是 Cloudflare 层面的，应用里塞绕行既不可靠也不合规；
  把代理做成一个明确的设置项，能不能抓由用户的网络决定，界面上也能一眼看出 403 的原因。

## 十二、后续可以加的

- 分镜导出为 ZIP（图 + 提示词 + 元数据）
- 一次出 4 张候选，人工挑一张再放大
- 用同一 seed + 角色定妆做「同人不同景」的连续组图
- 接入 ComfyUI 的 ControlNet / IPAdapter 做姿势与脸部锁定
- 书库全文检索：按角色名定位章节，选中出场段落直接生图
- 抓取队列并行：多本书同时抓，按域名限速而不是全局串行
- 适配器热更新：站点改版时不用改代码，只换一份选择器配置
