# WPAgent 运行伪代码说明

本文用伪代码描述 WPAgent 从用户输入开始，到 Runtime 调度、Skill 加载、Tool 执行和 Lifecycle 更新之间的关系。

当前版本是讨论初稿，重点先说明主链路，不展开每个 Tool 的内部实现。

## 总体主链路

```text
符号约定：
  [Project]、[AgentRun]：Lifecycle 对象
  [Project.project_id]：Lifecycle 对象中的具体字段
  <simulation-planning>：具体 Skill
  {load_skill}、{run_wrf}：具体 Tool

零、初始化 Runtime 所需对象

all_tools = collect_all_grouped_tools（）
agent = WPAgent（tools=all_tools、模型配置、上下文压缩配置）
WPAgent.__init__（）内部：
    base_system_prompt = _load_system_prompt（）读取 config/system_prompt.md
    self._all_tools = 将 all_tools 整理成以工具名为键的完整工具仓库
    self._provider = OpenAIProvider（）或 AnthropicProvider（）

一、创建或恢复 Project 和 Conversation

if 入口是 main.py 且没有使用 --resume：
    [Project.project_id] = _new_id（"proj_cli"）
    [Conversation.conversation_id] = _new_id（"conv_cli"）
    [Project] = ProjectManager.create_project（[Project.project_id]）
    [Conversation] = ConversationManager.create_conversation（
        [Project.project_id]、[Conversation.conversation_id]
    ）

elif 入口是 main.py 且使用了 --resume：
    [Project.project_id]、[Conversation.conversation_id] = _resolve_resume_target（）
    [Project.active_conversation_id] = [Conversation.conversation_id]

elif 入口是前端新建对话：
    [Project.project_id] = defaultProjectId（）
    [Conversation.conversation_id] = "conv_" + generateId（）
    createProject（）调用 POST /api/projects 创建 [Project]
    createConversation（）调用 POST /api/projects/{project_id}/conversations 创建 [Conversation]

二、接收用户消息并创建 AgentRun

user_input = 用户输入的一条消息

if user_input 为空：
    不创建 [AgentRun]
    继续等待用户输入

elif main.py 中 user_input 是 "exit" 或 "quit"：
    退出 CLI 对话循环

else：
    if 入口是 main.py：
        [AgentRun.agent_run_id] = new_agent_run_id（）
        [AgentRun]、[Trace] = start_agent_run（
            [Project.project_id]、
            [Conversation.conversation_id]、
            [AgentRun.agent_run_id]、
            trigger_type="cli_message"
        ）
        [AgentRun.lifecycle_status] = "running"

    elif 入口是前端：
        request_body = {
            "message": user_input，
            "project_id": [Project.project_id]，
            "conversation_id": [Conversation.conversation_id]
        }
        POST /api/agent-runs（request_body）
        ensure_agent_run_scope（）确认 [Project] 和 [Conversation] 已存在

        if 当前已有 queued、running 或 cancelling 的 [AgentRun]：
            返回 HTTP 409
        else：
            [AgentRun.agent_run_id] = new_agent_run_id（）
            [AgentRun]、[Trace] = start_agent_run（lifecycle_status="queued"）
            启动 AgentRunExecutionManager._run_agent_run（）后台线程
            后台线程将 [AgentRun.lifecycle_status] 更新为 "running"
            前端调用 followAgentRun（）订阅 AgentRun 的 SSE 事件

    messages = load_conversation_messages（
        [Project.project_id]、[Conversation.conversation_id]
    ）
    agent._messages = messages

三、进入 WPAgent.run（）并恢复 RuntimeContext

content = agent.run（
    user_input，
    [Project.project_id]，
    [Conversation.conversation_id]，
    [AgentRun.agent_run_id]
）

lifecycle_state = initialize_lifecycle_state（
    [Project.project_id]、[Conversation.conversation_id]
）
[RuntimeContext] = RuntimeContextManager.get_context（
    [Project.project_id]、[Conversation.conversation_id]
）

if [RuntimeContext] 存在：
    lifecycle_state.simulation_case_id = [RuntimeContext.simulation_case_id]
    lifecycle_state.workflow_step_id = [RuntimeContext.workflow_step_id]
else：
    lifecycle_state 只包含 [Project.project_id] 和 [Conversation.conversation_id]

四、意图分类并首次加载 Skill 和 Tool

provider = self._provider
intent_data = classify_intent（provider、user_input）

classify_intent（）内部：
    rule_text = 读取 app/capabilities/task_routing/intent_rule.md
    classifier_messages = [
        Message（role="system"、content=rule_text），
        Message（role="user"、content=user_input）
    ]
    classifier_response = provider.chat（
        classifier_messages、tools=None、temperature=0
    ）
    cleaned = _extract_json_from_llm（classifier_response.content）

    if cleaned 是合法 JSON：
        intent_data = json.loads（cleaned）
    else：
        retry_messages = classifier_messages + 首次错误回复 + JSON 格式纠正提示
        retry_response = provider.chat（retry_messages、tools=None、temperature=0）
        intent_data = json.loads（_extract_json_from_llm（retry_response.content））

skill_names = intent_data.get（"skills_to_load"、[]）

if "simulation-planning" in skill_names：
    skill_names = ["simulation-planning"]
    resolved_skill_names = SkillLoader.resolve_required_skill_names（skill_names）
    resolved_skill_names = ["lifecycle-management"、"simulation-planning"]
    skill_docs = [<lifecycle-management>、<simulation-planning>]

elif skill_names 为空：
    skill_docs = []

else：
    skill_docs = SkillLoader.load_many_with_dependencies（skill_names）

tool_group_names = []
for skill_doc in skill_docs：
    tool_group_names += skill_doc.metadata["tool_groups"]

selected_tools = collect_tools_for_groups（tool_group_names）
active_tools = build_active_tools（all_tools、selected_tools）
active_tools 同时加入以下基础 Tool：
    {inspect_path}、{list_files}、{read_file}、{search_files}、{search_text}
    {ssh_execute}、{remote_connection_status}、{check_remote_env}
    {web_search}、{fetch_webpage}、{browser_read_page}、{load_skill}

tool_schemas = build_tool_schemas（active_tools）
system_prompt = base_system_prompt + SkillLoader.build_prompt_context（skill_docs）

preparation = RuntimePreparation（
    intent_data=intent_data，
    active_tools=active_tools，
    tool_schemas=tool_schemas，
    tool_group_names=tool_group_names，
    loaded_skill_names=[skill_doc.name for skill_doc in skill_docs]，
    system_prompt=system_prompt
）

self._tools = preparation.active_tools
self._tool_schemas = preparation.tool_schemas
self._capability_state.stage_skill_names = preparation.loaded_skill_names
self._provider.config.system_prompt = preparation.system_prompt

persist_lifecycle_state（
    lifecycle_state，
    active_skill_names=self._capability_state.all_skill_names（），
    active_tool_groups=preparation.tool_group_names
）
同步 lifecycle_state 中的案例和步骤指针到 [AgentRun] 与 [Trace]

self._messages.append（Message（role="user"、content=user_input））
trace_recorder = start_trace（
    [Project.project_id]、
    [Conversation.conversation_id]、
    [AgentRun.agent_run_id]、
    user_input、
    self._provider.config.system_prompt、
    self._tool_schemas
）

五、执行 LLM 与 Tool 多轮循环

cleanup_orphan_tool_calls（self._messages）

for round_index 从 1 到 MAX_TOOL_ROUNDS：
    runtime_context_data = lifecycle_state_to_dict（lifecycle_state）
    compaction = ContextCompactor.prepare（
        self._messages、
        self._provider.config.system_prompt、
        self._tool_schemas、
        runtime_context_data
    ）
    response = provider.chat（
        messages=self._messages，
        tools=self._tool_schemas，
        temperature=0.1
    ）

    if provider.chat（）发生上下文超限：
        emergency = ContextCompactor.prepare（force=True）
        if emergency.changed：
            再调用一次 provider.chat（）
        else：
            content = LLM 调用错误文本
            结束循环

    elif provider.chat（）发生 API 超时：
        继续下一轮 LLM 调用

    elif provider.chat（）发生连接错误或其他异常：
        content = LLM 调用错误文本
        结束循环

    self._messages.append（
        Message（role="assistant"、content=response.content、tool_calls=response.tool_calls）
    ）

    if response.tool_calls 为空：
        final_content = handle_final_response（response、self._messages）

        if response.content 中包含文本形式的伪工具调用且仍允许纠正：
            删除刚加入的 assistant Message
            加入要求使用真实 function calling 的 system Message
            继续下一轮 LLM 调用
        else：
            content = final_content
            结束循环

    else：
        tools_snapshot = self._tools 的当前副本
        pending_transition = None
        pending_recovery_reason = None

        for tool_call in response.tool_calls：
            if tool_call.name == "load_skill"：
                base_state = pending_transition.state if pending_transition 存在
                             else self._capability_state
                base_tools = pending_transition.active_tools if pending_transition 存在
                            else self._tools
                transition = build_capability_transition（
                    skill_names_json=tool_call.input["skill_names_json"]，
                    mode=tool_call.input.get（"mode"、"stage"），
                    reason=tool_call.input.get（"reason"、""），
                    current_state=base_state，
                    current_tools=base_tools，
                    all_tools=self._all_tools
                ）
                requested_documents = transition.requested_documents
                将 requested_documents 中的完整 SKILL.md 正文作为 tool Message 加入 self._messages
                pending_transition = transition
                本分支由 Runtime 直接处理，不调用 {load_skill} 的 entrypoint
                continue

            if Runtime 已收到中断信号：
                将当前及剩余 tool_call 写成 skipped tool Message
                content = "【用户中断】"
                结束循环

            fn = tools_snapshot.get（tool_call.name）

            if fn 不存在：
                将“未知工具”作为错误 tool Message 加入 self._messages
                continue

            parameter_names = inspect.signature（fn.entrypoint）中的参数名
            if parameter_names 包含 project_id：
                tool_call.input["project_id"] = [Project.project_id]
            if parameter_names 包含 conversation_id：
                tool_call.input["conversation_id"] = [Conversation.conversation_id]
            if parameter_names 包含 simulation_case_id 且当前指针非空：
                tool_call.input.setdefault（
                    "simulation_case_id"、[SimulationCase.simulation_case_id]
                ）
            if parameter_names 包含 workflow_step_id 且当前指针非空：
                tool_call.input.setdefault（
                    "workflow_step_id"、[WorkflowStep.workflow_step_id]
                ）

            result_str = fn.entrypoint（**tool_call.input）
            if fn.entrypoint（）抛出异常：
                result_str = json.dumps（{"status":"error"、"error":异常信息}）

            result_str = postprocess_tool_result（tool_call.name、result_str）
            if result_str 是合法 JSON：
                result_data = json.loads（result_str）
            else：
                result_data = result_str

            if tool_call.name == "create_simulation_case" 且 result_data["status"] == "ok"：
                {create_simulation_case} 创建 [SimulationCase]
                [Conversation.active_simulation_case_id] = result_data["simulation_case_id"]
                [SimulationCase.lifecycle_status] 初始通常为 "planning"

            elif tool_call.name == "create_workflow_steps" 且 result_data["status"] == "ok"：
                {create_workflow_steps} 创建一组 [WorkflowStep]
                [SimulationCase.active_workflow_step_id] = result_data["active_workflow_step_id"]
                [SimulationCase.lifecycle_status] = "ready"

            elif tool_call.name == "update_workflow_step_status" 且 result_data["status"] == "ok"：
                if 目标 [WorkflowStep.lifecycle_status] == "running"：
                    设置 [WorkflowStep.started_at]
                    [SimulationCase.lifecycle_status] = "running"
                elif 目标状态是 "blocked" 或 "failed"：
                    [SimulationCase.lifecycle_status] = "blocked"
                elif 目标状态是 "completed"：
                    设置 [WorkflowStep.completed_at]
                    自动查找下一个依赖已满足的 pending [WorkflowStep]
                    if 找到下一个步骤：
                        [SimulationCase.active_workflow_step_id] = 下一个步骤的 workflow_step_id
                    [SimulationCase.lifecycle_status] 不自动变为 "completed"

            elif tool_call.name == "generate_namelist" 且 result_data["status"] == "succeeded"：
                {generate_namelist} 在本地生成 namelist.wps 和 namelist.input
                登记对应的 [Artifact] 和 lifecycle_status="draft" 的 [ConfigVersion]

            elif tool_call.name == "run_wrf"：
                {run_wrf} 创建或读取 [SoftwareRun]
                绑定 WPS、WRF [ConfigVersion] 和输入 [Artifact]
                [SoftwareRun.lifecycle_status] = "running"
                if provider_wrf（）成功：
                    [SoftwareRun.lifecycle_status] = "completed"
                    登记远程运行目录 [ExternalRef]、输出 [Artifact] 和日志 [Artifact]
                else：
                    [SoftwareRun.lifecycle_status] = "failed"

            recovery_reason = block_active_workflow_step_for_tool_error（
                lifecycle_state、tool_call.name、result_str
            ）
            if recovery_reason 非空：
                [WorkflowStep.lifecycle_status] = "blocked"
                [WorkflowStep.status_reason] = recovery_reason
                [SimulationCase.lifecycle_status] = "blocked"
                pending_recovery_reason = recovery_reason

            remember_lifecycle_ids（lifecycle_state、tool_call.input）
            if result_data 是 JSON 对象：
                remember_lifecycle_ids（lifecycle_state、result_data）
            将 result_str 作为 tool Message 加入 self._messages
            persist_lifecycle_state（lifecycle_state）
            同步当前案例和步骤指针到 [AgentRun] 与 [Trace]

        if pending_recovery_reason 非空：
            pending_transition = build_capability_transition（
                skill_names_json='["recovery-management"]'，
                mode="append"，
                reason=pending_recovery_reason
            ）

        if pending_transition 非空：
            self._capability_state = pending_transition.state
            self._tools = pending_transition.active_tools
            self._tool_schemas = pending_transition.tool_schemas
            self._provider.config.system_prompt =
                base_system_prompt + pending_transition.active_documents 的完整正文
            [RuntimeContext.active_skill_names] = self._capability_state.all_skill_names（）
            [RuntimeContext.active_tool_groups] = pending_transition.tool_group_names

        runtime_hint = build_lifecycle_hint（lifecycle_state）
        if runtime_hint 非空：
            self._messages.append（
                Message（role="user"、content="[RuntimeContext] " + runtime_hint）
            ）
        继续下一轮 LLM 调用

六、结束运行并持久化结果

final_content = finalize_run（content、trace_recorder）
更新 [Trace.metadata.runtime_status]
发送 final 事件
WPAgent.run（）返回 final_content

if WPAgent.run（）正常返回：
    append_user_message（user_input、[AgentRun.agent_run_id]）
    if final_content 非空：
        append_assistant_message（final_content、[AgentRun.agent_run_id]）

    if 入口是 main.py：
        if final_content == "【用户中断】" 或 agent.is_interrupted == True：
            [AgentRun.lifecycle_status] = "cancelled"
        else：
            [AgentRun.lifecycle_status] = "completed"

    elif 入口是前端后台线程：
        if [AgentRun.lifecycle_status] == "cancelling"：
            [AgentRun.lifecycle_status] = "cancelled"
        else：
            [AgentRun.lifecycle_status] = "completed"

elif main.py 捕获 KeyboardInterrupt：
    agent.interrupt（）
    持久化 user Message 和内容为 "【用户中断】" 的 assistant Message
    [AgentRun.lifecycle_status] = "cancelled"

elif WPAgent.run（）抛出异常：
    将异常写入 [AgentRun.error] 和 [TraceEvent]
    [AgentRun.lifecycle_status] = "failed"

if 入口是前端：
    前端通过 SSE 接收 reasoning、thinking、tool_start、tool_end、final 和 agent_run_status
    final 事件填充页面中的 assistant Message
```

## Skill、Tool、Lifecycle 的关系

```text
Skill 决定“当前阶段应该怎么想”
Tool 负责“把具体动作做出来”
Lifecycle 记录“任务现在处于什么状态”
Runtime 负责“把三者串起来”
```

## 简化伪代码

```python
def handle_user_message(user_message):
    agent_run = create_agent_run(user_message)
    context = load_runtime_context(agent_run)

    append_message(conversation, role="user", content=user_message)

    while agent_run.is_active:
        messages = build_messages(
            system_prompt=load_system_prompt(),
            conversation=load_conversation_messages(),
            skills=context.loaded_skills,
            lifecycle=context.lifecycle_snapshot,
        )

        tools = build_tools(context.loaded_tool_groups)

        response = call_llm(messages=messages, tools=tools)

        if response.has_tool_calls:
            for tool_call in response.tool_calls:
                result = execute_tool(tool_call, context)

                if tool_call.name == "load_skill":
                    context.loaded_skills.add(result.skill_name)
                    context.loaded_tool_groups.update(result.tool_groups)

                if tool_call.name in lifecycle_tools:
                    context.lifecycle_snapshot = reload_lifecycle(context)

                append_tool_result(conversation, tool_call, result)

            continue

        append_message(conversation, role="assistant", content=response.content)
        finish_agent_run(agent_run)
        break
```

## 生命周期的关键位置

```text
用户只是闲聊：
  只记录 Conversation 和 Message
  不创建 SimulationCase

用户提出明确数值模拟任务：
  创建 SimulationCase
  创建 WorkflowStep 列表
  RuntimeContext 指向当前 SimulationCase 和当前 WorkflowStep

某个阶段开始实际执行：
  WorkflowStep 从 pending 变为 running

某个阶段遇到可恢复问题：
  WorkflowStep 变为 blocked
  Runtime 或提示词要求加载 recovery-management

问题恢复后：
  原 WorkflowStep 从 blocked 回到 running

某个阶段满足该阶段完成条件：
  WorkflowStep 变为 completed
  Runtime 自动切换到下一个可执行 WorkflowStep

用户要求的最终结果全部满足：
  SimulationCase 变为 completed
```

## 需要特别注意的规则

- Skill 加载成功，不等于 WorkflowStep 完成。
- Tool 执行成功，不等于 WorkflowStep 完成。
- WRF、PALM 或 WRF4PALM 单次运行成功，不等于 SimulationCase 完成。
- 是否完成，要以用户需求是否被满足为准。
- 遇到错误时，优先进入恢复流程，而不是随意跳过当前阶段。
