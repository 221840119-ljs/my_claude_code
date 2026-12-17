"""
shell 工具：支持后台模式的 run_command，外加 job_kill；自检对高危命令强制走审批，对简单的只读命令直接放行。
"""
import re
import shlex

from pydantic_ai import RunContext
from pydantic_ai.exceptions import ModelRetry

import permissions

from ..deps import AgentDeps

def _background_notice(job_id: str) -> str:
    return f"已进入后台任务，稍后给您回复。任务 ID：{job_id}"


async def run_command(
    ctx: RunContext[AgentDeps], command: str, run_in_background: bool = True
) -> str:
    """
    启动 shell 命令后立即返回任务 ID。完成通知会发给主 agent，附带输出文件路径。
    不要轮询等待，也不要把启动成功当作命令执行成功。

    Args:
        command: 要执行的 shell 命令
        run_in_background: 兼容旧调用，所有命令均在后台执行
    """
    if ctx.deps.launch_command is not None:
        job_id = await ctx.deps.launch_command(command)
    else:
        job = await ctx.deps.require_registry().spawn_shell(command)
        job_id = job.id
    return _background_notice(job_id)


async def job_kill(ctx: RunContext[AgentDeps], job_id: str) -> str:
    """
    终止一个正在运行的后台 job（它的整个进程树都会被终止）。

    Args:
        job_id: 要终止的 job id（如 "b3k9f02qx"）
    """
    if ctx.deps.kill_background_job is not None:
        if not await ctx.deps.kill_background_job(job_id):
            raise ModelRetry(f"job {job_id} 不存在或已经结束")
        return f"job {job_id} 已终止"

    registry = ctx.deps.require_registry()
    job = registry.get(job_id)
    if job is None:
        raise ModelRetry(f"job {job_id} 不存在")
    if not registry.kill(job_id):
        return f"job {job_id} 已经结束（{job.status}），无需终止"
    return f"job {job_id} 已终止"


# 高危命令的特征：删除文件、提权、直写磁盘
DANGEROUS_PATTERNS = [
    r"\brm\b",
    r"\bsudo\b",
    r"\bdd\b",
    r"\bmkfs\w*\b",
]


# 只读命令白名单（Unix 常见命令 + Windows cmd 等价命令，二者都放行才能跨平台生效）
READONLY_COMMANDS = {"ls", "cat", "head", "tail", "grep", "wc", "pwd", "dir", "type", "where", "findstr"}
# 串联、管道、重定向和命令替换都可能夹带写操作
SHELL_META = re.compile(r"[;&|<>`$\n]")


def is_readonly_command(command: str) -> bool:
    """
    保守地判断命令是否只读：必须是白名单里的单条命令，不带任何 shell 元字符。
    """
    if SHELL_META.search(command):
        return False
    try:
        tokens = shlex.split(command)
    except ValueError:
        return False
    return bool(tokens) and tokens[0] in READONLY_COMMANDS


def run_command_self_check(args: dict):
    """
    run_command 的权限自检：命中高危特征就要求审批，确认只读就直接放行，其余交给通用规则。
    """
    command = args.get("command", "")
    if any(re.search(pattern, command) for pattern in DANGEROUS_PATTERNS):
        return "ask"
    if is_readonly_command(command):
        return "allow"
    # 既不危险也不能确认只读，交给通用规则决定
    return None


# 把自检挂到权限模块的注册表上
permissions.register_self_check("run_command", run_command_self_check)
