# 从一张首帧到第一份可执行的像素程序

[逐次请求和视频](https://pixelworld-audit.pages.dev/runs/) · [论文](../docs/media/PixelWorld.pdf) · [原项目](https://github.com/Sphere-AI-Lab/PixelWorld)

独立复现实验。依据算法 1 与附录 A.3 录入任务文本、生成约束，自行实现工具参数、调度、隔离、提交门槛和记录。正式实验用 `gpt-6.2-sol`、`high`，作者演示用 GPT-6.3-Astra。两例由两个独立的 API 子智能体从空目录开始，各自串行调用工具，两例可同时运行。每个只收到当例图文、统一规格和工具说明。没有传入参考视频、掩码、作者代码或另一会话的记录。任务内部不再委派。

|案例|首份通过|首稿行数|至首稿|首稿输入 / 输出|完整请求|全程|全程输入 / 输出|
|---|---:|---:|---:|---:|---:|---:|---:|
|[Physics-IQ 0019](https://pixelworld-audit.pages.dev/runs/#ball)|4|154|159.31 s|11,444 / 6,430|8|246.47 s|58,380 / 7,143|
|[RoboJudge 0041](https://pixelworld-audit.pages.dev/runs/#grasp)|7|82|141.34 s|22,382 / 3,859|21|381.80 s|227,134 / 7,823|

首份通过指执行成功、保存 120 帧 RGB uint8 数组、首帧与输入完全相同。首稿和终稿各自脱离探测文件复跑，均在同一平台逐帧复现。格式通过不保证物理正确。机械臂终稿仍留有暗影。播放用 MP4 有损，所有比较基于编码前数组。

- 小球首稿前第 3 次直接写完整程序，耗时 110.15 秒。没有失败重写或相同 PNG 的重复反馈。
- 机械臂首稿前 5 次准备耗时 89.84 秒（只计模型和工具）。第 1 次重看首帧，第 5 次另存裁图后未读取，两次共 37.97 秒、676 输出 token。重复信息与未消费的输出是可检验的候选。调用内可能已完成部分规划，尚未通过消融测得可节省时间。
- 文本协议预试验把同一回复的多条命令误作一段 Python。两例重写时与失败草稿有序匹配的非空行分别为 114/126、83/135。单独报告接口影响。另有两次原生工具联调因相对路径检查中断，记录在 `native/`。
- 模型用时含网络和排队。输入含缓存，输出含推理计数。只保存接口可见回复和 token 统计。机械臂第 14 次后一次未收到回复，重发相同的第 15 次输入。全程钟表时间约 493.92 秒，表内扣除中断时间，未返回的用量未知。

## 复跑

Python 3.11 以上，独立 venv。支持 macOS Seatbelt，或隔离的 Linux 计算环境中带 libseccomp、chroot 和降权权限的启动器。生成的代码在受限子进程中离线执行。使用专用机器或容器，不在环境内放凭证。API 驱动从环境变量指定的私有文件读取密钥，不记录请求头。

```sh
python3.11 -m venv ../env
source ../env/bin/activate
python -m pip install -r harness/requirements.txt
python -m unittest harness.test_runtime harness.test_world
python -m harness.prepare ../inputs
export PW_URL=https://YOUR_GATEWAY/v1/responses
export PW_KEY_FILE=/private/path/to/key
python -m harness.run ../inputs/ball ../output/formal/ball
python -m harness.run ../inputs/grasp ../output/formal/grasp --width 1152
python -m harness.replay ../output/formal/ball
python -m harness.replay ../output/formal/grasp
```

使用 [Google DeepMind Physics-IQ](https://github.com/google-deepmind/physics-IQ-benchmark) 的 switch frame 和 base description（CC BY 4.0），以及 [HuggingFriends RoboJudge-Bench](https://huggingface.co/datasets/HuggingFriends/RoboJudge-Bench) 的 Shared-50 初始 PNG 和 generation_prompt（CC BY-NC 4.0）。`prepare.py` 按固定版本和哈希取输入。实验中前者用 macOS 解码，Linux JPEG 解码可能略有差异。统一 Lanczos 缩至 720 高，宽分别为 1280、1152。自定义任务提供 `first_frame.png` 和 `prompt.txt`。

## 目录与记录

|文件|用途|
|---|---|
|`prompts.py`|固定任务协议与原生工具定义。`--mode text` 为预试验|
|`client.py`, `run.py`|逐次传输、记录、预算、第一会话未响应时 `--resume`|
|`world.py`, `artifact_io.py`|写入、执行或临时探测、查看、提交。修改使当前候选失效|
|`runtime.py`, `linux.py`|限制工作路径、网络、子进程和运行时间|
|`replay.py`, `archive.py`|独立重放、逐帧比对、无损传输与哈希验证|
|`test_*.py`|提交、请求重建、隔离与异常测试|
|`../lab/`|案例注释、网页和构建程序。结果目录独立放在 Git 外|

预算上限为 5 次会话、单会话 100 万输出 token。另有运行保护，每次请求最多 32,768 输出 token、每例最多 80 次请求与合计 10 万输出 token。正式运行均第一会话提交，未触发保护。

每次请求位于 `session-1/NNN/`。`input.json` 保存全部消息，图片通过相对路径和 SHA-256 引用，`client.encode` 可还原请求体。`response.json` 保存可见输出和用量，`event.json` 新增工具结果与计时，`view-*.png` 是实际返回的预览。`accepted.json` 指向首稿和提交版本，`replay.json` 保留复跑证据。

从完整归档构建页面用 `python -m lab.build ../output ../public`。`lab/cases.json` 绑定本次运行的逐条注释，自行重跑时按新轨迹改写，避免把旧分析套到新结果上。调试、预试验和正式记录分开。网页只发布选定的程序、编码视频和日志，禁止直接发布原始工作目录。

## 书店人物实验

[四个独立会话与同步回放](https://pixelworld-audit.pages.dev/bookshop/) · [输入](../lab/bookshop/) · [情节灵感](https://github.com/ziplab/ATAS/tree/main/examples/bookstore)

从同一张原创参考图和同一段英文要求出发，人物倾斜红书，照片滑落，近景再次拍摄同一事件，最后回到原机位。`--spatial` 增加共享三维轨迹和相机重投影要求，模型决定空间结构与动作。`--texture` 允许一次静态纹理调用。两种扩散实验中，模型都选择生成首帧不可见的灯塔照片。未提供动作、分割、相机轨迹或外部资产。没有接入 ATAS 的重建、注册或跨场景记忆服务。

|首稿|纯程序|加入一次纹理工具|输出变化|
|---|---|---|---|
|原始流程|129.10 s，5,168 token|129.14 s，4,101 token|−20.6%|
|共享三维轨迹|137.46 s，6,343 token|140.01 s，5,176 token|−18.4%|

每组一次。两个会话各自自由编程，代码路径、修订次数和 API 等待可能不同。原始组的缩进失败与三维组的空替换失败均由工具引入，已保留原始记录并修复解析器。三维扩散组第 11–13 次修改耗时 60.49 秒、输出 1,917 token。结束时源码与第 10 次相同，期间没有新执行反馈。不能将这段时间直接视为可节约量。

工具 `texture.py` 通过标准输入向独立 `flux_worker.py` 发送描述和尺寸。GPU 端使用本地 FLUX.2 Klein 4B，BF16、4 步、seed 1107。重放仅使用本次生成的 `texture.png` 和源文件，不需再加载权重。纹理工具的完整延迟在两次实验中为 26.68 和 17.26 秒。另起进程复测同一任务，首张预热后五次推理中位数为 0.294 秒，六个 PNG 的 SHA-256 均与原始生成相同。未测常驻服务的完整端到端延迟和货币成本。

```sh
export PW_TEXTURE_CMD="python -B harness/flux_worker.py /path/to/FLUX.2-klein-4B"
python -m harness.run lab/bookshop ../output/formal/human
python -m harness.run lab/bookshop ../output/formal/hybrid --texture
python -m harness.run lab/bookshop ../output/formal/spatial --spatial
python -m harness.run lab/bookshop ../output/formal/spatial-flux --spatial --texture
```

`PW_TEXTURE_CMD` 也可以是远端 GPU 的 SSH 启动命令。实验环境为 torch 2.13.0+cu130、diffusers 0.37.0、transformers 5.12.1，普通会话无需这些依赖。`lab/diagnose.py` 根据原记录重放缩进补丁并测量同一纹理任务的推理延迟。`lab/swap.py` 仅针对原始纯程序首稿，固定随机数、运动和相机，只替换绘图函数的返回值。黑白探针界定可见区域。共 1,380,008 / 110,592,000 个像素变化，区域外零变化。为保持随机状态，原来的绘图函数仍然执行，所以此对照只检验外观替换。

三维组全程分别为 28、34 次调用，耗时 863.74、878.21 秒，输出 18,159、24,811 token。扩散组第 24–26 次调用又回到上一版，历时 100.38 秒。两段反复编辑总共耗时 160.87 秒，输出 4,921 token。程序的空间关系、投影和重访仍需校验。两个版本原机位人脸区的像素都完全静止。

[人物近景单独对照](https://pixelworld-audit.pages.dev/bookshop/#plate) 使用手写的[修补提示](../lab/bookshop/reference.md)，向内置 ImageGen 提供原图和扩散组第 62 帧预览，额外生成一张干净底图。`python -m lab.plate ../output` 用原始相机、照片投影、手部遮挡和投影阴影重放，核对第 56–90 帧以外的 85 帧逐像素相同。衣摆和袖口更连贯，手指仍有异常。握姿在近景保持静止，原图未提供的身体运动和面部表情尚未解决。该对照未获得图像生成耗时或用量，独立于四次自动实验。
