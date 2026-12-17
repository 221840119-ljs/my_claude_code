"""
模型配置：主 agent 装配（core.py）和 sub agent 模块（subagents.py）共用，两边都不必 import 对方。

classifier.py 和 memory/recall.py 在 agent 框架之外自己发请求，复用同一个 API Key、模型名和接口地址。
"""
import os

from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.deepseek import DeepSeekProvider

# 从环境变量读取 API Key
API_KEY = os.environ.get("DEEPSEEK_API_KEY")
if not API_KEY:
    raise RuntimeError("请先设置环境变量 DEEPSEEK_API_KEY")

MODEL_NAME = os.environ.get("MODEL", "deepseek-flash")
BASE_URL = "https://api.deepseek.com"

model = OpenAIChatModel(
    MODEL_NAME,
    provider=DeepSeekProvider(api_key=API_KEY),
)
