# AiAccelerate

从 VPSDance 拉取 AI 域名规则，生成四份 Quantumult X 分流文件。使用 Python 3 标准库。

| 文件 | 范围 | 策略组 |
| --- | --- | --- |
| `rules/openai.list` | ChatGPT、OpenAI API | OpenAI |
| `rules/anthropic.list` | Claude、Anthropic API | Claude |
| `rules/google-ai.list` | Antigravity、Gemini、AI Studio、NotebookLM | Google AI |
| `rules/ai-other.list` | 已在来源清单中选定的其他 AI 产品，例如 Cursor、Copilot、Grok | 其他 AI |

Google 普通服务使用独立的 `rules/google-services.list`，策略为 `Google 香港`。

## 更新

在项目根目录运行以下命令。

```sh
python3 update_rules.py --dry-run
python3 update_rules.py
git diff -- rules/
```

确认新增和删除后，提交 `sources.json` 与生成的 `rules/`。在 `sources.json` 里维护产品来源、Antigravity 的本地补充域名和共享排除项。全量 AI 来源用于发现候选规则，确认某个其他产品后可将它的单产品源加入 `ai-other`。脚本报告未发布规则和跨组覆盖。首版产物使用精确域名和域名后缀，上游关键词、IP 和 ASN 规则会在日志中列出。

## 在 QX 中使用

建立表中的四个策略组，分别订阅仓库发布链接下的四个规则文件。每条远程订阅指定对应的 `force-policy`，使用 `opt-parser=false`，把「其他 AI」放在三个专用组后面。确认命中后关闭此前的全量 AI 订阅，并检查旧的本地 AI 覆盖规则。

规则来源为 [VPSDance/ai-proxy-rules](https://github.com/VPSDance/ai-proxy-rules)。Google 清单中的 Antigravity 沙箱 API 也在 [QuixoticHeart/rule-set](https://github.com/QuixoticHeart/rule-set/blob/ruleset/quantumultx/ai.list) 的产物中交叉核对过。

## 国内直连、全球加速与 Google 服务

| 文件 | 合并来源 | 策略组 |
| --- | --- | --- |
| `rules/domestic.list` | RuleGo Direct、Direct+，以及 SukkaW 国内清单的域名规则 | direct |
| `rules/global.list` | RuleGo Proxy、dmulle12 GFW 域名，扣除已由 AI 专用规则覆盖的条目 | 全球加速 |
| `rules/google-services.list` | QuixoticHeart 的 Google 域名清单，覆盖搜索、Gmail、Drive、Maps、Google Play 等 | Google 香港 |

RuleGo 仍提供原有服务分流和直连例外。QuixoticHeart 的 Apple 和媒体单项可作为后续替换候选。MetaCubeX、v2fly 和 QuixoticHeart 汇总 AI 适合对照查漏。blackmatrix7 已归档，其规则可作为对照快照。

先更新 AI，再更新国内直连、全球加速和 Google 服务。生成器会扣除已由 AI 规则覆盖的域名。普通 Google 的父域名仍保留，QX 中将 Google AI 放在 Google 服务之前。Google 服务接收 Google 登录等公共入口的连接。Cloud Run、App Engine 等共享托管后缀交给原有策略。

```sh
python3 update_rules.py
python3 update_network_rules.py --dry-run
python3 update_network_rules.py
git diff -- rules/
```

[QX 七组配置](qx-filter.conf) 中的订阅地址使用本仓库的 `master` 分支。发布后，将片段合入现有配置。停用旧的 AI 全量、直连修正、隐私保护、国内网站、全球加速和代理修正订阅，保留 TikTok、Google Voice、Telegram、国际媒体、港台番剧、Apple 和微信的专用订阅，放到片段标注的位置。`[filter_local]` 的既有 `geoip`、`final` 仍按用户配置执行。

若本机已有指向旧 AI 策略的 Antigravity 本地规则，把对应策略改为 `Google AI`。曾在本地写过 Google 香港的精确域名规则时，合入后检查它们的策略与订阅一致。

来源 [RuleGo](https://github.com/ConnersHua/RuleGo/tree/master) · [SukkaW](https://github.com/SukkaW/Surge) · [dmulle12](https://github.com/dmulle12/Quantumult-X-Rules)

Google 域名来源 [QuixoticHeart/rule-set](https://github.com/QuixoticHeart/rule-set/tree/ruleset/quantumultx)。
