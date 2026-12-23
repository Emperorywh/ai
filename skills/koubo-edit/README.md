# koubo-edit · 中文口播精剪

用 Codex 和本地剪辑脚本，把中文单人口播剪成一条带中英双语字幕的竖屏视频。适合知识分享、产品介绍和操作演示。当前版本 **1.2.0**。

| 想做什么 | 剪辑方式 |
| --- | --- |
| 纯口播 | 从多次录制中选条，剪掉口令、重复和失误，按语气调整停顿，保留本人原声 |
| 口播＋演示 | 讲观点时人物全屏，讲动作时演示居中、本人缩到右上角圆窗。可标来源、圈出细节、短暂定格 |
| 续剪或补拍 | 按文件顺序建立统一时间轴，保留原文件名和片内时间，方便换条和定位补录句子 |

**第一次使用建议先跑通一条 15～30 秒的纯口播，保留原眼神。** 确认声音、字幕和导出正常后，再加演示或视线修正。

> 仓库提供剪辑规则、预设和脚本。Python、FFmpeg、语音模型、字体和可选的 NVIDIA Maxine 需要在电脑上另行配置。脚本负责分析、渲染和检查，选条、校订、翻译、分镜与审片由 Codex 或剪辑者完成。单独运行 `-Analyze` 只会得到候选稿。

[运行条件](#运行条件) · [安装技能](#安装技能) · [配置运行库](#配置运行库) · [环境自检](#环境自检) · [让 Codex 剪第一条](#让-codex-剪第一条) · [手动运行](#手动运行) · [常见问题](#常见问题)

## 运行条件

| 项目 | 当前脚本支持的范围 |
| --- | --- |
| 系统 | Windows x64。下文命令用 PowerShell 7。剪辑引擎用到 Windows 专用接口，未适配 macOS、Linux 和 WSL |
| 显卡 | 需要 NVIDIA 驱动及支持 CUDA、NVDEC/CUVID、H.264 NVENC 和 HEVC Main10 NVENC 的显卡。已在 RTX 4070 Ti 上试剪。**关闭视线修正仍需要 NVIDIA 显卡** |
| Python | 完整版 CPython 3.11 x64，带 pip。避免使用忽略 `PYTHONPATH` 的嵌入版 |
| 口播原片 | 正向 9:16 竖屏、恒定帧率、方形像素、BT.709 SDR 视频范围、H.264 或 HEVC、`yuv420p` 或 `yuv420p10le`，有同步音轨。建议先用 1080×1920，开启视线修正时短边至少 896 像素。多段口播需编码参数、帧率、画幅、色彩和时基兼容 |
| 演示素材 | 本地 SDR 视频，可用横屏录屏。默认等比放入演示区并静音 |
| 磁盘 | 运行库的上级目录要能写入。除原片外还会生成代理、音轨、两版渲染和缓存。开启眼神修正约需 1.03 MB/入选源帧，30 fps 的 10 分钟素材仅眼区缓存就约 19 GB |
| 成片 | MP4，HEVC Main10、BT.709、48 kHz 双声道 AAC，烧入中英字幕。播放设备需支持 10 位 HEVC |

## 安装技能

请在能读写本机素材目录、执行 PowerShell 的 Codex 环境中使用。按 [Codex 技能说明](https://developers.openai.com/codex/skills/) 安装到当前用户的 `$HOME\.agents\skills`，或只放在某个项目的 `.agents\skills`。选一个位置即可。

有 Git 时，在一个尚无 `ai` 子目录的文件夹里打开 PowerShell，执行以下命令。已有仓库副本时从仓库的上一级目录开始，跳过第一行。

```powershell
git clone --depth 1 https://github.com/Emperorywh/ai.git ai
$skill = Join-Path $HOME '.agents\skills\koubo-edit'
if (Test-Path -LiteralPath $skill) { throw '技能已存在，请先检查本地修改，避免覆盖' }
New-Item -ItemType Directory -Force -Path (Split-Path $skill) | Out-Null
Copy-Item -LiteralPath '.\ai\skills\koubo-edit' -Destination $skill -Recurse
Test-Path -LiteralPath "$skill\SKILL.md"
```

没有 Git 时可[下载仓库 ZIP](https://github.com/Emperorywh/ai/archive/refs/heads/main.zip)，解压后将 `skills\koubo-edit` 整个文件夹复制到同一位置。确认 `SKILL.md` 位于 `koubo-edit` 的第一层。重新打开 Codex 会话，输入 `$koubo-edit` 查看能否选中。

## 配置运行库

下面各段在**同一个 PowerShell 7 窗口**按顺序运行。示例使用 D 盘，没有 D 盘就改第一段的 `$rt`。若已安装在 `$HOME\.codex\skills` 或其他目录，请让 `$skill` 指向实际位置。

```powershell
$ErrorActionPreference = 'Stop'
$skill = Join-Path $HOME '.agents\skills\koubo-edit'
$rt = 'D:\KouboStudio\runtime'
$py = Join-Path $rt 'python\python.exe'
$ff = Join-Path $rt 'bin\ffmpeg.exe'
$new = Join-Path $skill 'scripts\koubo.ps1'
$env:KOUBO_RUNTIME = $rt
foreach ($dir in 'bin','extras','fonts','para') {
    New-Item -ItemType Directory -Force -Path (Join-Path $rt $dir) | Out-Null
}
```

路径优先级为启动参数 `-Runtime`、环境变量 `KOUBO_RUNTIME`、[内置默认值](assets/defaults.json)。上面的环境变量只对本窗口及其子进程生效。若路径不同，可在 Windows 的用户环境变量中添加 `KOUBO_RUNTIME` 并重启 Codex，或在每次任务中告诉它运行库路径。

```text
KouboStudio/
├─ runtime/
│  ├─ python/python.exe
│  ├─ extras/                 Python 依赖
│  ├─ bin/                    ffmpeg.exe、ffprobe.exe 和配套 DLL
│  ├─ fonts/                  NotoBold.otf、Caption.ttf
│  ├─ para/                   model_quant.onnx、tokens.json、am.mvn、config.yaml
│  └─ maxine/                 可选，视线修正所需的 DLL 和 models/
├─ work/                      默认工程目录，首次建工程时生成
└─ projects/                  按工程号隔离的缓存，自动生成
```

### 1. Python 和依赖

从 [Python Windows 下载页](https://www.python.org/downloads/windows/) 选择有 64 位安装程序的 Python 3.11 版本。自定义安装时保留 pip，将安装位置设为 `$rt\python` 对应的实际目录，例如 `D:\KouboStudio\runtime\python`。确认该目录直接包含 `python.exe`、`Lib` 和 `DLLs`。普通虚拟环境的 `Scripts\python.exe` 路径与启动器预期不同。

已安装完整版 Python 3.11 x64 的用户可以复用已有目录。在确认 `$rt\python` 尚不存在、`py -3.11` 指向所需解释器后，用目录联接让启动器找到它。这一步和上面的自定义安装二选一。

```powershell
$pythonHome = py -3.11 -c "import sys; print(sys.base_prefix)"
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath "$pythonHome\python.exe")) { throw '未找到 Python 3.11' }
New-Item -ItemType Junction -Path "$rt\python" -Target $pythonHome | Out-Null
```

首次安装时，向空的 `extras` 目录安装[依赖清单](scripts/engine/requirements.txt)。额外限定 JAX 版本，方便 pip 与 MediaPipe 0.10.21 和 NumPy 1.26.4 一起解析。

```powershell
& $py -V
& $py -m pip install --only-binary=:all: --target "$rt\extras" `
    -r "$skill\scripts\engine\requirements.txt" 'jax==0.4.38' 'jaxlib==0.4.38'
if ($LASTEXITCODE -ne 0) { throw '依赖安装未完成，请检查 Python 版本及软件源' }
$env:PYTHONPATH = "$rt\extras"
```

### 2. FFmpeg 和显卡

从 [FFmpeg 官方下载页的 Windows 构建列表](https://ffmpeg.org/download.html#build-windows) 选择含 NVIDIA 加速、libass 和 zscale 的 64 位构建。将压缩包 `bin` 中的 `ffmpeg.exe`、`ffprobe.exe` 及其依赖直接放进 `$rt\bin`。如果只有系统 PATH 中的 FFmpeg，启动器仍会提示缺少组件。

### 3. 中文语音识别模型

使用 [ModelScope 上的 Paraformer 中文离线长音频 ONNX 模型](https://www.modelscope.cn/models/iic/speech_paraformer-large-vad-punc_asr_nat-zh-cn-16k-common-vocab8404-onnx/files?Revision=v2.0.5)，版本 `v2.0.5`。可从文件页手动下载以下四个文件，或用命令下载。模型本体约 258 MB。

```powershell
$model = 'https://www.modelscope.cn/models/iic/speech_paraformer-large-vad-punc_asr_nat-zh-cn-16k-common-vocab8404-onnx/resolve/v2.0.5'
foreach ($name in 'model_quant.onnx','tokens.json','am.mvn','config.yaml') {
    $target = Join-Path "$rt\para" $name
    if (!(Test-Path -LiteralPath $target)) {
        Invoke-WebRequest -Uri "$model/$name" -OutFile $target
    }
}
$hash = (Get-FileHash -LiteralPath "$rt\para\model_quant.onnx" -Algorithm SHA256).Hash
if ($hash -ne '80fa5c8a87f5ae77ea2dc233ad220b9415343c8681d538e59f019f2acc837694') {
    throw '模型校验失败，请检查文件版本或是否误下载了网页'
}
```

识别在本机通过 ONNX Runtime 的 CPU 后端运行。脚本依赖四路输出计算字级时间。两路输出的模型、流式版和 PyTorch 权重不能直接替换。

### 4. 中英字幕字体

中文用 [Noto Sans CJK SC Bold](https://github.com/notofonts/noto-cjk/blob/main/Sans/OTF/SimplifiedChinese/NotoSansCJKsc-Bold.otf)。英文用 [Inter 可变字体](https://github.com/google/fonts/tree/main/ofl/inter) 生成静态字重 610 的 `Caption.ttf`。ASS 字幕还会用内部字体名 `Inter Caption` 查找字体，单改文件名容易发生字体回退。

以下命令下载两份源字体及其许可文件，已有文件会跳过。若已经有匹配的 `NotoBold.otf` 和 `Caption.ttf`，可直接进入自检。

```powershell
$env:PYTHONPATH = "$rt\extras"
$noto = 'https://raw.githubusercontent.com/notofonts/noto-cjk/main/Sans'
$inter = 'https://raw.githubusercontent.com/google/fonts/main/ofl/inter'
$fonts = @{
    'NotoBold.otf' = "$noto/OTF/SimplifiedChinese/NotoSansCJKsc-Bold.otf"
    'Noto-LICENSE.txt' = "$noto/LICENSE"
    'InterVar.ttf' = "$inter/Inter%5Bopsz,wght%5D.ttf"
    'Inter-OFL.txt' = "$inter/OFL.txt"
}
foreach ($name in $fonts.Keys) {
    $target = Join-Path "$rt\fonts" $name
    if (!(Test-Path -LiteralPath $target)) {
        Invoke-WebRequest -Uri $fonts[$name] -OutFile $target
    }
}
@'
import sys
from pathlib import Path
from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
d = Path(sys.argv[1])
if not (d / 'Caption.ttf').exists():
    f = instantiateVariableFont(TTFont(d / 'InterVar.ttf'), {'wght': 610, 'opsz': 14})
    names = {1:'Inter Caption', 2:'Regular', 4:'Inter Caption',
             6:'Inter-Caption', 16:'Inter Caption', 17:'Regular'}
    for i, text in names.items():
        f['name'].removeNames(nameID=i)
        f['name'].setName(text, i, 3, 1, 0x409)
    f.save(d / 'Caption.ttf')
'@ | & $py -B - "$rt\fonts"
if ($LASTEXITCODE -ne 0) { throw '字体生成失败' }
```

### 5. 视线修正（可选）

默认配置开启视线修正。**没有 Maxine 也可以先剪**，在建工程后、执行 `preview` 前，把该工程 `制作\project.json` 中的 `"eye_enabled": true` 改成 `"eye_enabled": false`。这只影响当前工程。

需要视线修正时参考 [NVIDIA AR SDK 安装说明](https://docs.nvidia.com/maxine/ar/latest/WindowsARSDK/InstalltheARSDK.html)，按显卡架构准备含 Gaze Redirection 的运行库。当前 [调用代码](scripts/engine/maxine.py) 验证过 AR 0.8.7 Ada，其他版本需确认接口兼容。`$rt\maxine` 下需要 `nvARPose.dll`、`NVCVImage.dll`、配套的 CUDA/TensorRT 等 DLL，以及相匹配的 `models` 文件夹。只安装 SDK Core 不能完成视线修正。

## 环境自检

继续使用刚才的窗口。换窗口后先重新执行「配置运行库」开头的变量设置。下面的检查不会处理你的拍摄素材。

```powershell
$env:PYTHONPATH = "$rt\extras"
$env:PYTHONNOUSERSITE = '1'
nvidia-smi --query-gpu=name,driver_version,memory.free --format=csv
if ($LASTEXITCODE -ne 0) { throw '请检查 NVIDIA 驱动' }
& "$rt\bin\ffprobe.exe" -version | Select-Object -First 1
$checks = @{
    '-encoders' = @('h264_nvenc','hevc_nvenc')
    '-decoders' = @('h264_cuvid','hevc_cuvid')
    '-filters' = @('ass','zscale','scale_cuda','loudnorm','atempo')
}
foreach ($flag in $checks.Keys) {
    $list = & $ff -hide_banner $flag 2>&1 | Out-String
    foreach ($item in $checks[$flag]) {
        if ($list -notmatch "\b$item\b") { throw "FFmpeg 缺少 $item" }
    }
}
& $ff -v error -f lavfi -i 'color=s=1080x1920:r=30' -frames:v 3 `
    -pix_fmt p010le -c:v hevc_nvenc -profile:v main10 -f null -
if ($LASTEXITCODE -ne 0) { throw 'HEVC Main10 试编码失败，请检查显卡和驱动' }
@'
import sys, json, struct
from pathlib import Path
import cv2, mediapipe as mp, numpy, scipy, soundfile, pyloudnorm
import onnxruntime as ort, kaldi_native_fbank, pypinyin
from PIL import ImageFont
rt = Path(sys.argv[1])
assert sys.version_info[:2] == (3, 11) and struct.calcsize('P') == 8
assert mp.solutions.face_mesh.FaceMesh
for file, family in [('NotoBold.otf','Noto Sans CJK SC'), ('Caption.ttf','Inter Caption')]:
    assert ImageFont.truetype(str(rt/'fonts'/file), 40).getname()[0] == family, file
p = rt/'para'
assert (p/'am.mvn').is_file() and len(json.loads((p/'tokens.json').read_text('utf8'))) == 8404
m = ort.InferenceSession(str(p/'model_quant.onnx'), providers=['CPUExecutionProvider'])
assert [v.name for v in m.get_outputs()] == ['logits','token_num','us_alphas','us_cif_peak']
print('Python, fonts and ASR OK')
'@ | & $py -B - "$rt"
if ($LASTEXITCODE -ne 0) { throw '请检查上方第一条 Python 错误' }
```

看到 `Python, fonts and ASR OK` 且没有硬件报错后，用一段真实短片继续验证解码、字幕和声音。以上检查未加载 Maxine，视线效果要看实际试片。

## 让 Codex 剪第一条

在 Codex 中打开素材文件夹。以下示例按需选用，文件名换成你的实际文件名。没有台本可以按实录剪，但无法据此判断哪些原稿内容漏录了。

**纯口播**

> 用 $koubo-edit 剪辑当前目录的「口播.mp4」，参考「提词稿.txt」。保留原眼神，删掉重录和口误，保留自然停顿。按实录制作中英字幕，检查音画同步后，只把成片.mp4 放回当前目录。

**多段口播＋演示**

> 用 $koubo-edit 按「开场.mp4」「讲解.mp4」的顺序合剪，参考「分镜.md」。以我的声音为主，讲到实际操作时播放「演示」文件夹里的录屏，把我缩成右上角白边圆窗。解释原因、提问和总结时切回全屏。演示静音。请完成分镜配置、试剪和审片，有需要补拍的句子告诉我原文件名和时间点。

**后续补拍**

> 保留上次认可的成片。只用「补拍.mp4」替换第二段讲解里说错数字的整句，重查字幕、演示切点和音量，另存新版。

如果没有配置 Maxine，在上述任意提示词中加上「保留原眼神，设置 eye_enabled 为 false」。如果不使用默认的 D 盘路径，也请提供运行库的完整路径。

在同一台电脑续剪时，附上原工程路径能更准确地复用选条和分镜。需要后续返修时，明确要求保留工程与缓存。

## 手动运行

熟悉命令行的用户也可以逐步操作。下文仍使用前面的 `$rt`、`$new` 和 `$skill`。示例从一段纯口播开始，先把 `$media` 和文件名改成自己的。

### 1. 建工程并分析

```powershell
$media = 'E:\视频\第一期'
$job = Join-Path (Split-Path $rt) ('work\demo-' + [guid]::NewGuid().ToString('N'))
& $new -Video "$media\口播.mp4" -Script "$media\提词稿.txt" -Project $job -Runtime $rt -Analyze
$edit = Join-Path $job '制作'
$run = Join-Path $edit '开始.ps1'
$cfg = Get-Content -LiteralPath "$edit\project.json" -Raw -Encoding utf8 | ConvertFrom-Json
$cache = $cfg.cache
```

- `-Project` 需要一个尚不存在的目录。记下控制台打印的工程路径。下次续作把 `$job` 设为这个路径，重新定义 `$edit`、`$run`、`$cfg` 和 `$cache`，不用重建工程。
- `-Script` 可省略。有台本时使用 UTF-8 纯文本，每个非空行是一段。省略 `-Analyze` 只建工程并探测，之后可执行 `& $run analyze`。
- 多段使用 `-Video @("$media\开场.mp4","$media\讲解.mp4")`。需要画中画时在建工程命令中加 `-Demo`。`-Video` 只传口播原片，录屏和宣传片写在分镜里。

### 2. 挑选录次、校订和翻译

先查看 `制作\数据` 下的 `候选选条.tsv`、`候选双语稿.txt` 和 `原声.json`，结合 `$cache` 下的 `proxy.mp4` 和 `orig.wav` 复听。把选定内容整理成以下两个 UTF-8 文件，放在 **`制作` 目录下**。下例只演示格式，时间和编号需要替换。

**`制作\选条.tsv`** 每行一个成片镜头，按空白分隔七列，依次为识别段号（从 0 起）、台本段号（从 1 起）、原片入秒、出秒、倍速、画面放大倍率、选用理由。多文件用合并后的源秒数，一条不能跨文件接缝。

```text
0 1 1.20 4.80 1.00 1.04 开场完整
2 2 8.10 12.30 1.03 1.00 第二次讲解更清楚
```

**`制作\双语稿.txt`** 每行一条字幕，首列是选条排好后的成片镜号，从 1 起。每镜至少一条。中文强调词可留空，最后一个 `|` 仍要保留。把所有「待译」替换为实际英文。

```text
1|怎么找出这段录音里的停顿？|How do you find pauses in a recording?|停顿
2|看这两段波形中间的空白|Look at the gap between the two waveforms.|空白
```

**仅 `-Demo` 工程**还需填写 `制作\分镜.json`。先用 `& $run edl` 看镜头时长。例如仅在第 2 镜显示录屏，其他镜头自动全屏。演示路径相对第一条口播原片所在的目录，入出点用演示源文件的秒数。最后一个片段会适配分组剩余时长。

```json
{
  "groups": [{
    "shots": [2, 2],
    "label": "波形对比",
    "clips": [{"file": "演示/录屏.mp4", "in": 3.0, "out": 7.1}]
  }],
  "marks": []
}
```

分镜和原声分别配置。画中画只是引入画面，录屏原声默认静音。需要让观众听到演示里的声音时，按[原声处理](references/audio-repair.md)设置 `demo_audio`，复听确认没有盖住口播。

### 3. 试片、渲染和验收

首次试剪建议把 `制作\project.json` 的 `eye_enabled` 改为 `false`。启用眼神修正时保留 `true`，在试片后查看 `$cache\compare.mp4`，上面是原眼神，下面是调整后的眼神。关闭后会跳过此对比片。

```powershell
& $run preview
```

检查控制台提示、眼神和演示素材。`preview` 核对时间轴与分镜，并按需生成视线试片。要看最终构图和双语字幕，继续运行下面的命令。

```powershell
& $run finish
Get-Content -LiteralPath "$edit\数据\技术核对.md" -Encoding utf8
$release = Join-Path (Join-Path $job $cfg.output) '成片.mp4'
Invoke-Item -LiteralPath $release
```

默认发布版在 `工程目录\内部验收\成片.mp4`。先看切点、字幕、圆窗、动作和口型，再听数字、专名及片尾。纯净版、对比片和字幕文件用于审片。确认通过后，用交付脚本将带字幕的成片复制到独立目录，自动核对 SHA-256。同名文件内容不同时会停止，避免覆盖。

```powershell
$review = Get-Content -LiteralPath "$edit\数据\定版核对.json" -Raw -Encoding utf8 | ConvertFrom-Json
& $py -I -B -X utf8 "$skill\scripts\deliver.py" $release "$media\发布" `
    --sha256 $review.sha256.'成片.mp4' --ffprobe "$rt\bin\ffprobe.exe"
```

### 4. 返修时按改动范围重跑

| 改了什么 | 在已有工程中运行 |
| --- | --- |
| 字幕、翻译或强调色 | `& $run recaption` |
| 只改演示素材、标题或圈选位置，圆窗镜号不变 | `& $run board render qc` |
| 原声修词、演示声或增益 | `& $run sound subs audit render qc` |
| 选条、变速、构图、圆窗镜号或视线强度 | 重新执行 `& $run preview`，复看后再执行 `& $run finish` |
| 新增或替换口播原片 | 另建工程，保留旧片，按原文件时间核对并复用已确认的剪辑决定 |

## 常见问题

| 现象 | 排查方法 |
| --- | --- |
| Codex 找不到技能 | 检查是否多套了一层文件夹，确认 `koubo-edit\SKILL.md` 存在。若使用 `.agents\skills`，请将[操作指南](references/workflow.md)中以 `.codex\skills` 为例的路径换成实际位置 |
| `ModuleNotFoundError` 或 `mediapipe` 没有 `solutions` | 检查运行库中的 Python、`extras` 和 `PYTHONPATH`。用 3.11 x64 和清单内的 MediaPipe 0.10.21。出现 `No matching distribution` 时检查 Python 版本、架构与镜像是否包含对应 Windows 包 |
| `Unknown encoder`、`No such filter`、`No capable devices` | 检查运行库内实际调用的 FFmpeg 构建、显卡功能和驱动。仅有 `nvidia-smi` 输出无法证明 Main10 可用 |
| `nvARPose.dll` 加载失败或 `NvAR 返回 …` | 检查配套 DLL 和模型架构，或在新工程中关闭 `eye_enabled` 后重跑试片 |
| 提示旋转、变帧率、HDR 或不兼容 | 在独立目录制作方向正确、恒定帧率、BT.709 SDR 的工作副本，核对时长和同步后再建工程。保留原片 |
| 停在候选稿、提示「待译」或「请按实录完成分镜」 | 检查正式选条、双语稿是否放在 `制作` 根目录，`-Demo` 工程还要填分镜。让 Codex 继续完成选条和翻译 |
| 想找失败原因或回收磁盘空间 | 先看 `制作\数据\执行记录.txt` 和对应的 `运行_*.log`。确认成片已交付且无需返修后，只清理该工程和 `project.json` 记录的专属缓存，保留共享的 `runtime` |

## 进阶说明

[完整工作流](references/workflow.md) · [选条与审片](references/editing.md) · [演示分镜与画中画](references/demo-editing.md) · [多段续剪与补拍](references/multi-source.md) · [原声处理](references/audio-repair.md) · [参数表](references/iteration.md)

剪辑脚本在本机处理媒体。工程和缓存中可能有原声、转写、脸部数据及绝对路径，请勿提交到公开仓库。使用 Codex 协助审片时，按自己的隐私要求决定可提供哪些内容。模型、字体、第三方组件和演示素材的使用与分发请遵循各自许可。
