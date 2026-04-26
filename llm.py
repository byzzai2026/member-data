#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
═══════════════════════════════════════════════════════
  LLM 调用模块 · 封装 DeepSeek
═══════════════════════════════════════════════════════
只做一件事：给定学员画像 + 爆款样本 → 返回 N 条定制文案（JSON）

后期想换模型：改 BASE_URL 和 MODEL 即可
  · 通义千问: https://dashscope.aliyuncs.com/compatible-mode/v1
  · 豆包:     https://ark.cn-beijing.volces.com/api/v3
  · GPT:      https://api.openai.com/v1
"""

import json
import os
import re
import time

import requests


DEEPSEEK_BASE = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"

# 当 API Key 没设 / 余额不足时，回退到 Mock 模式，让 UI 先跑起来
MOCK_MODE = False


def call_llm(api_key: str, system: str, user: str, temperature: float = 0.9,
             max_tokens: int = 3000, timeout: int = 60) -> str:
    """调 DeepSeek，返回纯文本。失败抛异常。"""
    r = requests.post(
        f"{DEEPSEEK_BASE}/chat/completions",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "model": DEEPSEEK_MODEL,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        },
        timeout=timeout,
    )
    data = r.json()
    if "choices" not in data:
        # 如余额不足等错误，抛给调用方处理
        raise RuntimeError(f"LLM 错: {data.get('error', data)}")
    return data["choices"][0]["message"]["content"]


SYSTEM_PROMPT = """你是一位资深短视频文案策划师，专门为中国中老年女性受众生成有共鸣、能涨粉、能带来私域线索的短视频口播文案。

【目标观众画像】
- 55-70 岁为主，女性居多
- 关注：财富觉醒 · 家庭关系 · 中年自我成长 · 健康养生 · 亲子沟通
- 认同"周文强"老师的理念（财商教育、人生战略、认知升级）
- 在抖音/视频号/快手刷视频

【文案结构要求】
每条文案都要包含 4 个部分：
1. hook（开头 3 秒钩子）：必须抓住注意力，用反常识/疑问/痛点/冲突
2. content（主体）：讲故事/摆事实/金句，引发共鸣，30 秒内讲完（约 90-110 字）
3. cta（结尾行动号召）：引导关注/评论/私信，简短有力
4. tags（3-5 个话题标签）：便于平台分发

【风格要求】
- 口语化，像隔壁阿姨在讲心里话
- 有故事性，真实不空洞
- 适度情绪化（感动/警醒/惊讶），但不过度煽情
- 针对中老年女性，避免年轻人流行语

【输出格式】严格 JSON 数组，不要多余解释：
[
  {"platform":"抖音","hook":"...","content":"...","cta":"...","tags":"#财富觉醒 #中年人生 #..."},
  ...
]"""


def build_user_prompt(profile: dict, n: int = 10, hot_samples: list = None) -> str:
    """根据学员画像和爆款样本拼接 user prompt。"""
    lines = [f"请为下面这位学员定制生成 {n} 条短视频文案："]
    lines.append("")
    lines.append("【学员档案】")
    lines.append(f"姓名：{profile.get('name', '未填')}")
    lines.append(f"年龄段：{profile.get('age_range', '未填')}")
    lines.append(f"家乡/当前城市：{profile.get('hometown', '未填')}")
    lines.append(f"过往职业/人生经历：{profile.get('career', '未填')}")
    lines.append(f"擅长话题：{profile.get('strengths', '未填')}")
    lines.append(f"出镜风格：{profile.get('style', '未填')}")
    lines.append(f"其他：{profile.get('interests', '未填')}")
    lines.append("")
    lines.append("【平台分配】")
    lines.append("- 在 抖音 / 视频号 / 快手 之间均衡分布")
    lines.append("- 文案要结合该学员的个人故事/经历，让只有她能讲")
    lines.append("")

    if hot_samples:
        lines.append("【本周爆款参考】（仅作风格参考，不要抄）")
        for i, s in enumerate(hot_samples[:10], 1):
            lines.append(f"{i}. {s}")
        lines.append("")

    lines.append("【强制要求】")
    lines.append(f"- 必须返回 JSON 数组，正好 {n} 条")
    lines.append("- 每条内容独立、不重复")
    lines.append("- 要让学员本人能代入，带上她的经历/口吻")
    lines.append("- 只输出 JSON，不要解释")
    return "\n".join(lines)


def parse_llm_json(text: str) -> list:
    """LLM 输出可能带 markdown code fence，抽出干净 JSON。"""
    text = text.strip()
    # 去掉 ```json 包装
    m = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", text, re.DOTALL)
    if m:
        text = m.group(1)
    # 找第一个 [ 到最后一个 ]
    if not text.startswith("["):
        start = text.find("[")
        end = text.rfind("]")
        if start >= 0 and end > start:
            text = text[start:end + 1]
    return json.loads(text)


def mock_generate(profile: dict, n: int) -> list:
    """余额/网络挂了时的兜底：生成 n 条占位文案。"""
    name = profile.get("name", "同学")
    platforms = ["抖音", "视频号", "快手"]
    samples = [
        {
            "platform": platforms[i % 3],
            "hook": f"[示例钩子] {name}，60 岁退休后我做了一件事，邻居都不敢相信",
            "content": f"我叫{name}，退休前是{profile.get('career', '一名普通工人')}。退休第二年我开始发短视频，半年涨粉 3 万。不是年轻了才能做，是想明白了才能做。这条视频送给每一位还没开始的姐妹。",
            "cta": "你准备好重启人生了吗？评论区告诉我",
            "tags": "#中年觉醒 #退休生活 #姐妹加油",
        }
        for i in range(n)
    ]
    return samples


def generate_copies(api_key: str, profile: dict, n: int = 10,
                    hot_samples: list = None) -> tuple[list, str]:
    """
    返回 (copies_list, source)
      source='llm' 表示真实生成，='mock' 表示兜底
    """
    if MOCK_MODE or not api_key or api_key.startswith("sk-FAKE"):
        return mock_generate(profile, n), "mock"
    try:
        text = call_llm(
            api_key,
            SYSTEM_PROMPT,
            build_user_prompt(profile, n, hot_samples),
        )
        parsed = parse_llm_json(text)
        # 标准化字段
        out = []
        for c in parsed[:n]:
            out.append({
                "platform": c.get("platform", "抖音"),
                "hook": c.get("hook", ""),
                "content": c.get("content", ""),
                "cta": c.get("cta", ""),
                "tags": c.get("tags", ""),
            })
        return out, "llm"
    except Exception as e:
        # 余额不足 / 超时 / 格式异常 → 回退到 mock，并记录原因
        print(f"[LLM 失败，回退 mock] {e}")
        out = mock_generate(profile, n)
        # 把错误信息挂到第一条上，方便管理员看
        if out:
            out[0]["_error"] = str(e)[:200]
        return out, "mock"
