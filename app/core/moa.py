#!/usr/bin/env python
# -*- coding: utf-8 -*-
# @Time : 2024/11/2 19:08
# @Author : 桐
# @QQ:1041264242
# 注意事项：
import agentscope
from agentscope import msghub
from agentscope.agents import DialogAgent, UserAgent
from agentscope.message import Msg
from app.core.config import OUTPUT_PATH, settings
import os
from app.core.tpl import tpl_env

model_configs = [
    {
        "config_name": "qwen-max-2025-01-25",
        "model_type": "dashscope_chat",
        "model_name": "qwen-max",
        "api_key": settings.QWEN_API_TOKEN,
    }
]


def moa_idea_iteration(topic="", user_prompt="", user_id="", task=None):
    """
    使用单一 Qwen 模型完成多意见聚合（MOA）流程

    Args:
        topic: 研究主题
        user_prompt: 用户输入的讨论提示
        user_id: 用户标识
        task: 任务对象（用于获取任务ID）

    Returns:
        str: 汇总后的MOA结果内容
    """

    task_id = getattr(task, 'request', {}).get('id', 'default_task_id') if task else 'default_task_id'
    file_path_prefix = fr"{OUTPUT_PATH}/{user_id}/{task_id}/{topic}/MOA"

    agentscope.init(model_configs=model_configs, save_api_invoke=True, save_log=True)

    system_prompt = (
        "You are a research expert whose primary goal is to identify promising, new, and key scientific problems "
        "based on existing scientific literature, in order to aid researchers in discovering novel and significant "
        "research opportunities that can advance the field."
    )

    dialogAgent_QwenA = DialogAgent(name="QwenA", model_config_name="qwen-max-2025-01-25", sys_prompt=system_prompt)
    dialogAgent_QwenB = DialogAgent(name="QwenB", model_config_name="qwen-max-2025-01-25", sys_prompt=system_prompt)
    dialogAgent_QwenC = DialogAgent(name="QwenC", model_config_name="qwen-max-2025-01-25", sys_prompt=system_prompt)

    dialogAgent_AC = DialogAgent(name="QwenAC", model_config_name="qwen-max-2025-01-25", sys_prompt=system_prompt)
    dialogAgent_Reviewer = DialogAgent(name="QwenReviewer", model_config_name="qwen-max-2025-01-25", sys_prompt=system_prompt)

    QwenA_message = dialogAgent_QwenA(Msg(name="User", role="user", content=user_prompt))
    QwenB_message = dialogAgent_QwenB(Msg(name="User", role="user", content=user_prompt))
    QwenC_message = dialogAgent_QwenC(Msg(name="User", role="user", content=user_prompt))

    os.makedirs(file_path_prefix, exist_ok=True)
    with open(fr"{file_path_prefix}/QwenA_{topic}_moa.md", 'w', encoding='utf-8') as f:
        f.write(QwenA_message.content)
    with open(fr"{file_path_prefix}/QwenB_{topic}_moa.md", 'w', encoding='utf-8') as f:
        f.write(QwenB_message.content)
    with open(fr"{file_path_prefix}/QwenC_{topic}_moa.md", 'w', encoding='utf-8') as f:
        f.write(QwenC_message.content)

    aggregation_tpl = tpl_env.get_template("prompt/moa/moa_idea_iteration_aggregation.tpl")
    data = {
        "Qwen_message": QwenB_message.content,
        "DeepSeek_message": QwenC_message.content,
        "Gemini_message": QwenA_message.content,
    }
    aggregation = aggregation_tpl.render(data=data)

    AC_message = dialogAgent_AC(Msg(name="User", role="user", content=aggregation))

    with open(fr"{file_path_prefix}/AC_{topic}_moa.md", 'w', encoding='utf-8') as f:
        f.write(AC_message.content)

    reviewer_prompt_tpl = tpl_env.get_template("prompt/moa/reviewer_prompt.tpl")
    Reviewer_prompt = reviewer_prompt_tpl.render()

    Reviewer_message = dialogAgent_Reviewer(Msg(name="User", role="user", content=Reviewer_prompt))

    with open(fr"{file_path_prefix}/Reviewer_{topic}_moa.md", 'w', encoding='utf-8') as f:
        f.write(Reviewer_message.content)

    agentscope.print_llm_usage()

    return AC_message.content


def moa_model(model_configs, agent_list, topic, user_prompt, systeam_prompt, ac_prompt="", ac_systeam="", stage=""):
    """
    通用的MOA执行接口，支持外部传入模型配置与代理列表

    Args:
        model_configs: 模型配置列表
        agent_list: 代理配置，形如{"main": "qwen-max-2025-01-25", "helper": ["qwen-max-2025-01-25", ...]}
        topic: 研究主题
        user_prompt: 用户输入的提示
        systeam_prompt: 系统提示
        ac_prompt: 汇总（AC）阶段提示
        ac_systeam: 汇总（AC）系统提示
        stage: 阶段标签，用于文件命名

    Returns:
        None
    """
    agentscope.init(model_configs=model_configs, save_api_invoke=True, save_log=True)
    system_prompt = ("You are an research expert whose primary goal "
                     "is to identify promising, new, and key scientific problems based on existing scientific "
                     "literature, in order to aid researchers in discovering novel and significant research "
                     "opportunities that can advance the field.")
    agents = {}

    for llm in agent_list['helper']:
        agent = DialogAgent(name=llm, model_config_name=llm, sys_prompt=system_prompt)
        agents[llm] = agent

    messages = {}
    for agent_key in agents:
        agent = agents[agent_key]
        message = agent(Msg(name="user", role="user", content=user_prompt))
        messages[agent_key] = message

    for message_key in messages:
        with open(
                fr"{OUTPUT_PATH}/{topic}/MOA/{message_key}_{topic}_{stage}.md",
                'w', encoding='utf-8') as f:
            f.write(messages[message_key].content)

    if ac_prompt != "" and agent_list['main'] != "":
        AC = DialogAgent(name="AC", model_config_name=agent_list['main'], sys_prompt=ac_systeam)
        AC_message = AC(Msg(name="user", role="user", content=ac_prompt))
        with open(
                fr"{OUTPUT_PATH}/{topic}/MOA/AC_{topic}_{stage}.md",
                'w', encoding='utf-8') as f:
            f.write(AC_message.content)

    agentscope.print_llm_usage()


def moa_table(model_configs=model_configs, topic='', draft='', user_id='', task=None):
    """
    使用单一 Qwen 模型完成评审表格与汇总流程

    Args:
        model_configs: 模型配置列表
        topic: 研究主题
        draft: 草稿内容
        user_id: 用户标识
        task: 任务对象（用于获取任务ID）

    Returns:
        None
    """
    task_id = getattr(task, 'request', {}).get('id', 'default_task_id') if task else 'default_task_id'
    file_path_prefix = fr"{OUTPUT_PATH}/{user_id}/{task_id}/{topic}/MOA"

    agentscope.init(model_configs=model_configs, save_api_invoke=True, save_log=True)

    role = ("You are a seminar reviewer responsible for evaluating research idea drafts. When reviewing, take into "
            "account the content of the draft as well as feedback from other reviewers. While recognizing the value "
            "in others' comments, your focus should be on providing a unique perspective that enhances and optimizes "
            "the draft. Your feedback should be concise, consisting of a well-constructed paragraph that builds on "
            "the ongoing discussion without replicating other reviewers' suggestions. Always strive to present your "
            "distinct viewpoint.")
    viewer = """Act a moderator in a seminar.  After the four reviewers have completed their evaluations, 
    you will need to comprehensively analyze the content of the idea draft as well as the valuable review comments 
    provided by each reviewer. Based on this, you are required to systematically summarize and integrate these review 
    opinions, ensuring that all key feedback and suggestions are accurately and comprehensively considered. The 
    output should strictly follow the format below: # Overall Opinions:

    # Iterative Optimization Search Keywords:
    - [Keyword 1]
    - [Keyword 2]
    - ..."""

    dialogAgent_Qwen1 = DialogAgent(name="Reviewer 1", model_config_name="qwen-max-2025-01-25", sys_prompt=role)
    dialogAgent_Qwen2 = DialogAgent(name="Reviewer 2", model_config_name="qwen-max-2025-01-25", sys_prompt=role)
    dialogAgent_Qwen3 = DialogAgent(name="Reviewer 3", model_config_name="qwen-max-2025-01-25", sys_prompt=role)

    dialogAgent_Viewer = DialogAgent(name="Viewer", model_config_name="qwen-max-2025-01-25", sys_prompt=viewer)

    with msghub(participants=[dialogAgent_Qwen1, dialogAgent_Qwen2, dialogAgent_Qwen3,
                              dialogAgent_Viewer]) as hub:
        hub.broadcast(Msg(name="Host", role="user",
                          content=f"Welcome to join the seminar chat! Now, The idea draft we need to discuss as "
                                  f"follows:\n{draft}"))

        dialogAgent_Qwen1()
        dialogAgent_Qwen2()
        dialogAgent_Qwen3()
        viewer_message = dialogAgent_Viewer()

    with open(fr"{file_path_prefix}/{topic}_review_moa.md", 'w', encoding='utf-8') as f:
        f.write(viewer_message.content)

    agentscope.print_llm_usage()
