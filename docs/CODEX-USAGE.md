# 在 Codex 中使用本项目

## 入口与资源

在 Codex 中打开本仓库并用中文描述需求。CLI、IDE 可通过 `/skills` 或 `$技能名` 选择技能；当前应用也可直接说“使用 start 技能”。

- 项目约定：根目录 `AGENTS.md`。
- Codex 工作流：`.agents/skills/<名称>/SKILL.md`。
- Codex 专业代理：`.codex/agents/<名称>.toml`。
- 共用文档、模板、规则、类型指南和辅助脚本：`.claude/`。
- 项目配置：`project.yaml`；个人覆盖：`project.local.yaml`。

不要把 `.claude/` 删除或整体改名。它是共用资源，不表示必须安装 Claude Code 才能使用这些文件。共用文档中的 Claude 产品行为描述不自动适用于 Codex。

## 工作流执行约定

这些约定适用于全部 Codex 技能及其引用的原版文档：

1. 先定位仓库根目录，再运行技能中写明的命令。共享脚本自行定位根目录；不要依赖当前目录恰好正确。
2. 原版的命令注入语法不由 Codex 自动执行。技能中的配置命令已改成明确步骤，必须实际运行并读取输出；不能把命令文字当成配置结果。
3. `sonnet`、`opus`、`haiku` 不是本项目的 Codex 模型配置。沿用当前会话模型，不擅自切换。
4. 文档中的 `/prototype` 等表示工作流名称。要执行下一个技能，明确读取 `.agents/skills/<名称>/SKILL.md` 后按其要求执行。
5. 参数是用户请求中的实际文字；`$ARGUMENTS` 等占位符不表示已有运行时变量。
6. `AGENTS.md` 中的文件引用需要明确读取，不依赖 `@路径` 导入。修改某个领域前，读取对应 `.claude/rules/` 规则和相关目录的 `CLAUDE.md`，但其权限、模型和运行环境描述以本指南及当前 Codex 会话为准。
7. 新增、修改、删除文件前遵循用户批准的范围；已批准的同一变更无需逐文件重复询问。范围扩大时先说明再征求确认。
8. 不提交 Git、不打标签、不推送，除非用户明确授权。参考文档中的自动提交步骤及脚本中的提交选项都不能代替授权；调用脚本前检查是否包含这些副作用。
9. 始终忽略任何层级的 `deploy/` 和 `target/` 目录；输出中文，文件使用 UTF-8 无 BOM。
10. 所有新方法、函数和类写说明；处理流程在方法内用 Step1、Step2、Step3 顺序注释；SQL 写 comment 说明。

## 原版工具名称的对应方式

| 文档中的名称 | Codex 中的执行方式 |
|---|---|
| Read、Glob、Grep | 使用现有文件工具或终端；优先 `rg`、`rg --files`，排除 deploy 和 target |
| Write、Edit | 使用当前文件修改工具；先取得对应变更范围的授权 |
| Bash、PowerShell | 使用当前终端工具；Windows 的 Bash 脚本使用 Git Bash，避免误用 WSL 启动器 |
| Skill | 读取相应 Codex 技能入口，再执行其步骤；不要求存在名为 Skill 的工具 |
| AskUserQuestion | 使用可用的提问工具；必须等待的决定也可直接在聊天中提问并结束本轮 |
| Agent | 只有用户或适用工作流要求委派时，使用当前子代理工具，指定角色、边界和输出；无工具时标记未执行，不假装已评审 |

专业代理的 TOML 是 Codex 配置；不要用原版 Markdown 代理的 YAML 规则来判断 TOML 是否有效。共用 `agent-check.sh` 和 `compat-inventory.sh` 主要检查原版 `.claude/`，其结果不能证明 Codex 适配通过。

## 自动检查

`.codex/hooks.json` 通过 `.codex/hooks/dispatch.py` 调用原版 `.claude/hooks/`，原有 `.codex/hooks/*.sh` 副本保留，不参与新入口的注册。

- 根据 Git 根目录定位入口，不包含某台电脑的仓库绝对路径。
- Windows 优先根据 Git 的安装位置寻找 Git Bash；不会误用系统的 WSL Bash 启动器。
- 命令检查只检查命令文字，不执行待检查的命令。
- `apply_patch` 按文件转换为原脚本理解的内容预览；写入后的资源检查读取实际文件。
- 无法精确还原的补丁、无法读取的文件、缺失工具和超时会明确标记为未评估，不算通过。
- 删除和移动的源文件提供人工复核提示；不会伪造空文件来代替删除检查。
- 告警、上下文及阻止结果转换为 Codex 的 JSON 输出；阻止结果保留退出码 2。
- `SessionStart`、`PreCompact`、代理开始和结束复用兼容的原版脚本。会话记录脚本可能写入 `production/session-logs/`。
- 普通终端读取没有原版 Read 工具的逐文件拦截。大文档仍需按章节读取。
- 原版代理产物检查依赖 Claude 会话格式，不直接复用。主代理必须核实任务指定产物及证据是否存在。
- 不注册原版 Stop 自动归档：它依赖原版会话格式。需要保存会话状态时按用户已批准的范围明确执行。

新建或变更的自动检查需要在 Codex 原生界面审核并信任。CLI 可用 `/hooks` 查看；不要通过绕过信任的启动参数代替审核。脚本测试通过与原生自动触发是两项不同的验证。若当前应用不提供相应界面，可用 Codex CLI 审核并验证，应用自身的触发仍单独记录。

本项目不新增全局配置，不通过 Claude 的 `settings.json` 修改 Codex 权限。

## 验证

从仓库根目录运行：

```powershell
python -B -m unittest discover -s studio-tests/codex -v
```

测试使用临时目录验证补丁还原、事件分发、原版脚本调用和反馈传递。配置结构检查在 Python 3.9 下使用本机已有的 PyYAML、pip 内置 tomli；Python 3.11+ 可使用标准库 tomllib。缺失解析器会报告跳过，不能当作结构检查通过。

共享配置读取的示例：

```bash
bash .claude/hooks/yaml-helper.sh resolve_config --keys workflow,automation,engine_values
```

上述检查不证明代理已经实际执行、自动检查已经获信任，也不证明游戏可玩。游戏还需要启动、操作和保留截图。

## 开发顺序

`start` 确定方向 → `prototype` 提问并展示简报 → 确认后制作 → 启动和试玩 → 每次调整一个问题。

当前默认是 `minimal`，引擎尚未配置。先做浏览器原型；只有用户确定方向后才写入项目目标、引擎等设置。需要正式工程时再执行 `setup-engine`。

## 官方参考

- [技能与调用策略](https://learn.chatgpt.com/docs/build-skills)
- [项目指令](https://learn.chatgpt.com/docs/agent-configuration/agents-md)
- [专业代理](https://learn.chatgpt.com/docs/agent-configuration/subagents)
- [自动检查及信任](https://learn.chatgpt.com/docs/hooks)
