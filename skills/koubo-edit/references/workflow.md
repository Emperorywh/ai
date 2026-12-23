# 操作入口与项目文件

以下路径均从本技能实际安装位置解析。示例中的素材名和目录需替换为本片真实路径。PowerShell 可用完整脚本路径调用，无需切换全局执行策略。

## 启动新片

```powershell
$skills = if ($env:CODEX_HOME) { Join-Path $env:CODEX_HOME 'skills' } else { Join-Path $HOME '.codex\skills' }
$new = Join-Path $skills 'koubo-edit\scripts\koubo.ps1'
& $new -Video '.\原片.mp4' -Script '.\台本.txt' -Analyze
```

- 多段实录按 [多段实录与补拍](multi-source.md) 用 `-Video @('.\开场.mp4','.\续录.mp4')`。按 [口播＋演示](demo-editing.md) 剪辑时加 `-Demo`，先写选条，再完成工程内的 `制作/分镜.json`。只有口播使用 `-Video`。需要本人修词或短演示声时读 [原声修补](audio-repair.md)。
- 省略 `-Project` 时，在运行库同级的 `work/工程号` 建立临时工程。需要指定临时工程时填交付目录以外**尚不存在**的路径。原片旁不自动建工程。省略 `-Analyze` 只建工程并探测，适合先查看陌生规格。工程已有时使用原入口，避免重复创建。非 UTF-8 文稿先提取为 UTF-8 工作副本，按语义一段一行。无稿省略 `-Script`，从转写生成按识别段编号的实录底稿。
- 本机组件位于 `D:\KouboStudio\runtime`。可用 `-Runtime` 或 `KOUBO_RUNTIME` 指定同结构的目录。独立缓存位于组件目录的同级 `projects\工程号`，含私密音视频和脸部中间数据。只复用运行组件，制作期间按工程号隔离缓存，完片核验后按下文清理。组件说明及迁移见 [偏好和迭代](iteration.md)。
- 口播原片适合 Windows、NVIDIA CUDA/NVENC、中文、单机位单人、正向 9∶16、恒定帧率、BT.709 SDR、H.264 或 HEVC。默认视线处理的原生局部窗口要求短边至少 896 像素。兼容规格也要先试片。混合规格原片、旋转标记、横屏口播、VFR、HDR、多人、未知色域等先探测并按本次需求适配工程副本，保留真实 PTS、色彩和画幅。不要绕过检查强行套用，独立可做的部分先推进。

## 阶段操作

若旧工程未记录技能版本、目录里有独立的 README.md，先读该工程的命令和配置。早期项目可能用 `edl test` 和 `resume` 组合，不能直接套新版命令或替换缓存路径。新版工程要另存时只改 project.json 中的 `output` 为新的内部验收子目录名，再根据修改范围执行。仅换目录且时间轴、字幕、眼神和声音均未改变时用 `render qc`，重新撰写或核对沿用的剪辑记录。

从启动输出读取工程路径，设 `$job` 为该路径。在 PowerShell 中运行以下命令。制作目录的脚本只更新本项目的衍生文件。

```powershell
$run = Join-Path $job '制作\开始.ps1'
$cfg = Get-Content -LiteralPath (Join-Path $job '制作\project.json') -Encoding UTF8 -Raw | ConvertFrom-Json
$cache = $cfg.cache
& $run inspect
```

| 调用 | 作用 |
|---|---|
| `& $run analyze` | 依次 inspect、prepare、asr、proxy、propose。建项目时用了 -Analyze 就不再重复 |
| `& $run preview` | 在选条确定后依次 edl、board、test。纯口播自动跳过分镜。先看试片及统计，效果不合适就调参重试 |
| `& $run board` | 演示模式核对分组、源入出与标注，按实录时钟制作演示片段。以最新的 edl 为准 |
| `& $run finish` | 依次 eyes、sound、subs、audit、render、qc。进行实测，接着按下文做主观审核 |
| `& $run resume` | 在试片有效时从视线阶段续作，按指纹复用已完成镜头。避免并行启动多份 |
| `& $run recaption` | 调整中英字幕和强调样式后，依次 subs、audit、render、qc |
| `& $run sound subs audit render qc` | 只改声音时更新母带、字幕时钟和合并结果 |
| `& $run qc` | 重读所有成片，重新做检测和音轨识别 |

可传一个或多个单独阶段名。若选条、变速或构图改变，先重跑 preview 再 finish。手动改 `数据/时间轴.json` 时用 test 代替 preview，保证号序、半开放帧区间、输出连续性和速度一致。修改眼区参数后重跑 test，再运行 finish。替换输入原片用新工程。不要将旧项目选条、时间点、面部坐标或字幕原样移植。

## 从分析到试片

1. 看 `制作/数据/原声.json` 的每字起止、`asr.json` 的近连续复查、`原声_dB.npy` 的每 10 毫秒能量、缓存中的 `takes*.jpg` 与 `proxy.mp4`。用缓存 `orig.wav` 听原声。代理固定宽 432、等比缩小，帧号乘以代理采样步长对应源帧。检查漏识别、多人和遮挡。必要时调整 `threshold_db` 后执行 `asr proxy propose`。
2. 结合 [选条与审片](editing.md) 从数据目录中的两份候选草稿整理正式文件，写在**制作目录**，文件名为 `选条.tsv` 和 `双语稿.txt`。候选按拼音相似度给出建议，包含错误、闲聊与重录。完整复核后由你完成选取、翻译和时间调整。不要把“待译”带进导出。
3. `选条.tsv` 每行按空白分隔七列。依次是识别段号、台本段号、原片入秒、出秒、倍速、构图放大倍率、选用原因。识别段号从 0 起，可用英文逗号连多个相邻识别段。台本非空行从 1 起。出点不含该帧。每行生成一个从 1 开始的成片镜头号。同一台本可多行，单条跨台本时记录主要段号，人工复核其他段的映射。镜头长度需允许完整发声和字幕阅读。
4. `双语稿.txt` 一条字幕一行，格式为 `镜头号|中文|自然英文|中文强调词`，末列可空但保留最后一个竖线。强调词用英文逗号分隔并在中文中原样出现。同一镜头可有多条，镜头顺序与选条一致，每镜头至少一条。专名、金额、英文缩写按实录校正。示例仅说明字段。

```text
0,1 1 2.12 6.36 1.02 1.04 保留问句与自然尾音
```
```text
1|你上一次真正休息|When was the last time|真正休息
1|是什么时候？|you really took a break?|
```

5. 在 `制作/project.json` 调整本片独有参数。[参数表](iteration.md) 说明各字段。自动选样优先覆盖常态、眨眼、转头和阅读，必要时用 `sample` 指定真实镜头号。单段超长可拆分到自然停顿。运行 preview，查看缓存 `compare.mp4`（上原下改，试片阶段无声）、`testall.jpg`（左原右改）、`blink.jpg`、`数据/试片复核.npy`。运行 sound 后对比片配上同时间轴的真实声音。全片关闭视线时用 `eye_enabled=false` 并保持独立的内部验收目录，避免沿用旧对比片。

## 内部检查

- `制作/数据/执行记录.txt` 和 `运行_*.log` 记录阶段与中断。渲染细节在缓存 `renders/*.log`。大项目保留充足空间，原生眼区缓存每个入选源帧约 1.03 MB，还需母带、代理、两版分段和成片空间。内存紧张时顺序渲染，必要时拆开双路复用源和眼区，避免代理升采样。
- 看数据目录的 `技术核对.md`、`定版核对.json`、`验收.json`、`台本匹配.json`、`比对_成片复听.json`、`字幕复核.json`、`眼部保护区间.csv`、`逐镜核对.csv`。按 `抽查图索引.json` 打开缓存内全部切点、字幕、构图图组。有眼区修正还要看 `高清眼区计数.json` 与 `inspect_eyes.png`。对异常镜头回查原片和实际成片前后帧，复听开头、切点、数字、重点和片尾。空警报不代表已人工通看。
- 按 [选条与审片](editing.md) 在工作区记录审片结论与缺口。多段原文件内时间见 `时间轴.json` 各镜 `original` 和 `技术核对.md`。演示模式逐页检查 `demo_review*.jpg`，左上为镜号、成片帧号和成片秒数。纯净版保留演示、题签、标注和音频，仅去掉双语字幕。每次重做后确认内部验收目录本轮文件、时钟与摘要一致，不能把旧验收带到新文件。若只加字幕且保留原成片，优先用无字版和当前最终时钟，避免再次裁切、叠字或重复修眼。

## 只交付带字幕发布版

`finish` 完成后先审片。工程内 `output` 指向内部验收目录，旧工程即使叫“交付”也只作为工作区。纯净版、三份 SRT 和视线对比片仅供校验。合并多段时只取合并后的最终发布版。用本轮复核通过的工程路径设置 `$job`，将 `$delivery` 设为用户的最终项目目录。以下命令读取该工程的定版摘要并核对成片。

~~~powershell
$cfg = Get-Content -LiteralPath (Join-Path $job '制作/project.json') -Raw -Encoding UTF8 | ConvertFrom-Json
$release = Join-Path (Join-Path $job $cfg.output) '成片.mp4'
$review = Get-Content -LiteralPath (Join-Path $job '制作/数据/定版核对.json') -Raw -Encoding UTF8 | ConvertFrom-Json
& (Join-Path $cfg.runtime 'python/python.exe') -I -B -X utf8 (Join-Path $skills 'koubo-edit/scripts/deliver.py') $release $delivery --sha256 $review.sha256.'成片.mp4' --ffprobe (Join-Path $cfg.runtime 'bin/ffprobe.exe')
if ($LASTEXITCODE -ne 0) { throw '成片交付未完成，保留工作区排查' }
~~~

打开返回的 `成片.mp4` 复查首中尾、字幕和声音。按技能正文收尾。只清理由本轮创建并确认无用户输入的临时工作区和对应缓存，核对绝对路径、工程号、日志与链接边界。显式指定的既有工程、原片和台本按原样保留。遇到同名不同内容的成片，不覆盖旧片，另选独立的项目交付位置。
