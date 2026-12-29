# 论文目录文件指纹清单（v4，本轮重建后实测）

- 生成时间：2026-12-29 15:20（Asia/Shanghai）
- 目录：`paper/`（**本轮原地重建**：docx / pdf / `checks/` 逐页 PNG 全部重出，过程文档同步更新；无另一份只读副本）
- 课程材料：`course_materials/`
- PDF 页数：**32 页**（A4 595.3×841.9 pt）；字体对象 **31 个，未嵌入 0 个**（含 `NotoSansDevanagari-Regular` 子集嵌入）
- 占位符：`【GitHub 仓库链接】` **0**、`【源代码清单】` **0**（已回填）；作者信息占位符 6 类 **7 处**（`【姓名】` 2、其余各 1）
- 模板残留：「模版」0、「模板」0、「示例」0、「待节点」0、「待填」0；绝对路径（`/workspace`、`/home/trae`、`C:\`）0；密钥类关键字 0
- 文档属性：docx `dc:creator` / `cp:lastModifiedBy` 已置空（原模板作者 `Jenny`）；PDF **无 `Author` 字段**，PDF 与 docx 内 `Jenny` 命中均为 0
- 文件数：论文目录 **60 个**（含本清单与 `SYNC_MANIFEST.md`）+ 课程材料 3 个；下表逐文件记录其中 **58 个**
- 哈希口径：下表均为本轮实测 sha256；**本清单与 `SYNC_MANIFEST.md` 互不记录对方哈希**（两份内容相同，避免自引用失效）

## 1. 关键交付物

| 交付物 | 页数 | 字节 | sha256 |
|---|---:|---:|---|
| `【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx` | 32 | 699,178 | `863651cf03ca23b1ca61a94679651aa6e63ebc2ffe3903cdc62fbcfd18419847` |
| `【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.pdf` | 32 | 2,034,691 | `e8d3a494865ebc04c923bb3893c6fa4ee88fb16a18c5d8cc6eed6803e14cafa5` |
| `paper.md` | — | 42,688 | `e3164fd66bf96ea4d9f7b7cf79dba241d749d4892f4d158d587643761cd7da9e` |
| `placeholders_checklist.md` | — | 8,147 | `224eb330468170da8032b46e8a421b4ef67c57e30aa24b8b40098945cb4b33a3` |
| `模板要求对照表.md` | — | 10,486 | `056f1b78fc2de2087ad52ba0f515a1bac49983fc25e0a2d3b078dc4e358f6e5e` |
| `示例残留清理清单.md` | — | 4,499 | `b40caf48da607bfcc7cf9d51b614bd74e8a92ef90906236c35f17193db5c7596` |
| `字体与天城文检查记录.md` | — | 5,782 | `780cbe8e823aee3a2d20f868cbb0b90b4209b719a0660561c9c53989b3e8a02d` |
| `节点13-14完成报告.md` | — | 15,299 | `89871bc80ea9c59b83acc6b25f6344fbf0fb5bd8136d208e14a6add701c04a03` |
| `data/数值-产物对照表.md` | — | 5,884 | `01e3dc693477fbf985ff904f14b994396ed6a9e485e5616b11a44ea688465ada` |
| `scripts/build_docx_template.py` | — | 19,697 | `748a6942179c670036c4dd6c39a252ab0237d5f7d0601adb778b951bbf8a517d` |

> v4 变更：docx / pdf 重新生成（封面回填仓库 URL、文末回填源代码清单，页数 31→32）；`scripts/build_docx_template.py` 以 `REPO_URL` / `SRC_LIST` 常量承载两处取值；`checks/pages/` 由 31 张增至 32 张。`paper.md`、`data/数值-产物对照表.md`、`data/paper_numbers.json`、`figures/` 未改动（哈希与上一版相同），即**论文数值、图表与正文未受影响**。

## 2. 课程材料

| 文件 | 字节 | sha256 |
|---|---:|---|
| `../course_materials/北大核心2019.doc` | 256,000 | `4d764dac9dd9a03145288d493bd75af36dd2d5d192341010109598bcada9f647` |
| `../course_materials/模板.docx` | 72,173 | `94cb57d0d09f999b2cfac223c647507199f716a27a802faa2111c6573dadea7d` |
| `../course_materials/说明.pdf` | 118,743 | `77609bdf6dac5e2c28e3e9e121aafabbf392cdc7ebbc2032183e7e5ebf2c02e5` |

## 3. 论文目录逐文件（58 个，按路径字典序）

| 文件 | 字节 | sha256 |
|---|---:|---|
| `archive/neutral_layout/【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx` | 705,688 | `c93b4dc4ec5aab6284a4c43a60c874da3396d64272426d26a7dcdec7c85dcfb2` |
| `archive/neutral_layout/【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.pdf` | 2,033,220 | `1b25e8519af8e6c5246b474c61ec57dc86e1f0b26b278595ae961660cc18a56d` |
| `checks/cover-01.png` | 83,218 | `4c334c4f1d4cecf2a4d44588dc216a47f5705c183f666bc1084b40cd70e4cdd2` |
| `checks/kw-03.png` | 91,927 | `a7d3963f1e788a08e1580c3f21611c38854dc02b286319da341e11cca17e8f17` |
| `checks/pages/p-01.png` | 83,218 | `4c334c4f1d4cecf2a4d44588dc216a47f5705c183f666bc1084b40cd70e4cdd2` |
| `checks/pages/p-02.png` | 124,441 | `ec691d1e355e4083d5bdddd90bf37f187eb7fa95846c3093789d4159f68c77e2` |
| `checks/pages/p-03.png` | 133,889 | `ce1472404c5b60fc80bf0ca9a1647d32fc3227e4c75031aaf8e59cecd34da3ab` |
| `checks/pages/p-04.png` | 185,691 | `6d7c9ff36e7ef82b4bd32c9c27eaf700282bcb939143423745060c93f9bb333f` |
| `checks/pages/p-05.png` | 124,073 | `0a99ae34437aa157e2479effd865db5095232b9db4e9264f5f97ae13a4dd80f1` |
| `checks/pages/p-06.png` | 124,685 | `59aa39584ba35dd2e525a84d212559f9857ae2bfa8e50ca709fd8b6877786d43` |
| `checks/pages/p-07.png` | 117,837 | `0a0317f6ddfb192eb79f91ecf405d14ec79a0d1c3d5458363f7057d1afe3fa2e` |
| `checks/pages/p-08.png` | 141,166 | `61c5150cec110e9ec574a96c6925a410822948527423986460608c9e50ae312d` |
| `checks/pages/p-09.png` | 111,482 | `f7a3e87b0982270b2e29afe48905ba1045c01c58b4d0431924376ee62898a08c` |
| `checks/pages/p-10.png` | 107,295 | `36ee1247cf1f8c94373561b1e9368532e316d1ea62f95255df65378e890ed852` |
| `checks/pages/p-11.png` | 132,345 | `5be2abe5dd8860b23902a198a2b2df88835782b619faeaade9340593a62b8097` |
| `checks/pages/p-12.png` | 73,653 | `46b37169b0a33f911caa336928a58a80e13335ec7cf2d5445ea1fe2d5a2d5a25` |
| `checks/pages/p-13.png` | 112,992 | `1fb4c4cf64bf3349915a84cf304fd34c6208cd62eaa87b322ef2f886b67de8c2` |
| `checks/pages/p-14.png` | 107,917 | `d3ddc1905b07c39374c39a3ccb5c9ed42a280afe8e9aa1ca5cb08b757381aaf7` |
| `checks/pages/p-15.png` | 119,953 | `2d67a60cb0cda67da0623c5fafa1f564d406b0fe555fe53645d09b2adf2e78f0` |
| `checks/pages/p-16.png` | 123,174 | `406faa8e7287e11536396ff850afaf315d66bfb46cd0ee9cb9e1dc0a975fa12d` |
| `checks/pages/p-17.png` | 111,062 | `ce665411d011124ca2600a163c9d0f2d69e218ca90be1438f02784979514864c` |
| `checks/pages/p-18.png` | 112,658 | `15aa7f87785b7e7d69bf22d028c777209b1d9f81a16375a587e6faa8c24e0785` |
| `checks/pages/p-19.png` | 139,214 | `6487280abd001e8a8087fb3c0dbc35136fbb6cc1666b9c9274a4535caafd536b` |
| `checks/pages/p-20.png` | 119,613 | `2e135d781c02baf46ebd2ba6ac2bfd78f8a9fce41527370903cdcaf6b71737b9` |
| `checks/pages/p-21.png` | 119,450 | `8e00dd796307007ea1c62d88b440091d85bd4ebc298c0ff922d4dd9db05248ba` |
| `checks/pages/p-22.png` | 136,335 | `98d3b2f9b5c8db3fc1e89a98ad172f318eb3c25951a7aa8116de9048937ad6c0` |
| `checks/pages/p-23.png` | 114,024 | `6b15294ce1118b817a1334b27fb17de63aa074f0256206ac9e4342d5af908687` |
| `checks/pages/p-24.png` | 128,132 | `3aa6ecea7b6d8d0a0d3b83ee3478bf172e716665fe582566dca043bc8c3302cf` |
| `checks/pages/p-25.png` | 96,034 | `2e29ee40e3d1232decbf99e7d59aac324933168e05e064f34c1bc582629c7200` |
| `checks/pages/p-26.png` | 123,381 | `e9527bac14574592782cc2c0899dca55a3d43d8cb9308b19090257c4e325875c` |
| `checks/pages/p-27.png` | 144,042 | `1e05945076db2b756980bb89f5aa7710fc490f33322addcbda0fbe61e1a40df3` |
| `checks/pages/p-28.png` | 109,744 | `af310fc09862194d0e130973f704af47dad63a1e25dddf2b8c617e4c27d2959f` |
| `checks/pages/p-29.png` | 114,709 | `c25f1c716f0e44122641fce5cb05e81d8b324dbe05e4602c91e0c8e345ec1429` |
| `checks/pages/p-30.png` | 140,853 | `56ebc043c1756e5da42e175c4ced5476e3d9fc110e274003580948feed5fdbc0` |
| `checks/pages/p-31.png` | 154,926 | `58ec32615c58a071703d4577a29afd97d64eee5397a9490540ed0bb9cbd17170` |
| `checks/pages/p-32.png` | 38,688 | `fc8a00929cc69e0fb42fc176e056790818225477713692d441bfaaa757af9222` |
| `data/paper_numbers.json` | 13,432 | `920c1cf4bd977ac04e12de86f38640258fcb4b49f9295df033555dfed1e0b1e8` |
| `data/数值-产物对照表.md` | 5,884 | `01e3dc693477fbf985ff904f14b994396ed6a9e485e5616b11a44ea688465ada` |
| `figures/fig1_filter_funnel.png` | 110,175 | `1bc2add13353b5f7ef75e08fb8761c1361dc678e13b79b7647aa62c59174e637` |
| `figures/fig2_framework.png` | 185,622 | `54ce3c75512211c7de6a52e230219dfcb9573ebbbc9d4493f4fa66ad940c0b2d` |
| `figures/fig3_main_hits1.png` | 115,268 | `b4a9e6b31d8732747e4e9fa03bbb4b967b49ba59fa1dc3c4e48954e0918ed0bf` |
| `figures/fig4_failure_types.png` | 195,212 | `b756fd26dc2f906ed719c6d407a1ae660a3cf73adcfa8d10f318f9674ebdce0f` |
| `figures/fig5_calibration.png` | 108,533 | `73943e8eed6a74a5f50e6a284eb4d55e2750e7674f1d224ac0d7458b386ba154` |
| `paper.md` | 42,688 | `e3164fd66bf96ea4d9f7b7cf79dba241d749d4892f4d158d587643761cd7da9e` |
| `placeholders_checklist.md` | 8,147 | `224eb330468170da8032b46e8a421b4ef67c57e30aa24b8b40098945cb4b33a3` |
| `scripts/build_docx.py` | 15,070 | `cb30955b8e1ba31402ddfe06bf6724f7fe6adc247fd3ba4c11e6402f23e108a3` |
| `scripts/build_docx_template.py` | 19,697 | `748a6942179c670036c4dd6c39a252ab0237d5f7d0601adb778b951bbf8a517d` |
| `scripts/build_paper_data.py` | 13,071 | `9ec808bf33a26ffd121eaad43ec765ae2d04511cdf68ec2f1e31746b3ea83b20` |
| `scripts/make_figures.py` | 8,921 | `d0f71f38cb1037e0a953cde5993896700ebad57c57f19d147f9244027f73cdcf` |
| `template/北大核心2019.doc` | 256,000 | `4d764dac9dd9a03145288d493bd75af36dd2d5d192341010109598bcada9f647` |
| `template/模板.docx` | 72,173 | `94cb57d0d09f999b2cfac223c647507199f716a27a802faa2111c6573dadea7d` |
| `template/说明.pdf` | 118,743 | `77609bdf6dac5e2c28e3e9e121aafabbf392cdc7ebbc2032183e7e5ebf2c02e5` |
| `【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.docx` | 699,178 | `863651cf03ca23b1ca61a94679651aa6e63ebc2ffe3903cdc62fbcfd18419847` |
| `【学号】_【姓名】_面向印地语的Wikidata检索增强多跳问答系统.pdf` | 2,034,691 | `e8d3a494865ebc04c923bb3893c6fa4ee88fb16a18c5d8cc6eed6803e14cafa5` |
| `字体与天城文检查记录.md` | 5,782 | `780cbe8e823aee3a2d20f868cbb0b90b4209b719a0660561c9c53989b3e8a02d` |
| `模板要求对照表.md` | 10,486 | `056f1b78fc2de2087ad52ba0f515a1bac49983fc25e0a2d3b078dc4e358f6e5e` |
| `示例残留清理清单.md` | 4,499 | `b40caf48da607bfcc7cf9d51b614bd74e8a92ef90906236c35f17193db5c7596` |
| `节点13-14完成报告.md` | 15,299 | `89871bc80ea9c59b83acc6b25f6344fbf0fb5bd8136d208e14a6add701c04a03` |

## 4. 目录结构

```text
paper/
├── 【学号】_【姓名】_面向…docx / .pdf、paper.md
├── 模板要求对照表.md、placeholders_checklist.md、示例残留清理清单.md
├── 字体与天城文检查记录.md、节点13-14完成报告.md、同步清单.md、SYNC_MANIFEST.md
├── data/（数值-产物对照表.md、paper_numbers.json）
├── figures/（fig1—fig5.png，300 dpi）
├── scripts/（build_docx_template.py、build_docx.py、build_paper_data.py、make_figures.py）
├── checks/（cover-01.png、kw-03.png、pages/p-01…p-32.png）
├── archive/（neutral_layout 备份）
└── template/（课程材料副本：说明.pdf、模板.docx、北大核心2019.doc）
```

## 5. 复验结论（本轮）

| 检查项 | 结果 |
|---|---|
| 页数 | 32 页（`pdfinfo` Pages=32），封面 1 页、无空白页 |
| 字体嵌入 | 31 个字体对象，未嵌入 0 个（`pdffonts`） |
| 天城文 | 第 11 页整句可提取、目检无方框；仅该段使用 `NotoSansDevanagari-Regular` |
| 模板示例残留 | 「模版」「模板」「示例」「79.1」「SARB」「HCP-MLR-PL」「示例作者」「作者一」「Pu, T」均为 0 |
| 绝对路径 | `/workspace`、`/home/trae`、`/Users/`、`file://`、Windows 盘符路径均为 0 |
| 密钥/身份 | `sk-`、`ghp_`、`api_key`、`password`、`token`、`qq.com`、`traeagent`、`示例QQ号` 均为 0；`Lmn2791113` 仅作为公开仓库 URL 的账号段出现 2 处 |
| 占位符 | 剩余 7 处（作者信息 6 类）；GitHub 链接与源代码清单 0 处 |
| 文档属性 | docx `dc:creator`/`cp:lastModifiedBy` 为空；`pdfinfo` 无 `Author` 行；`Jenny` 在 docx/pdf 中均为 0 |
| 正文一致性 | 第 2—30 页与上一版（31 页 PDF）逐页像素一致（`ImageChops.difference` 无差异） |
| 版本库 | 未 `git commit`、未 `git push`（工作区改动为本次回填与重生） |
