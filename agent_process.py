"""普通 sub agent 每个 job 使用独立进程，主会话负责审批、备份和通知。"""
import asyncio
import dataclasses
import json
import multiprocessing
import os
import signal
import threading
from multiprocessing.connection import Connection

from background_jobs import Job, JobRegistry, _kill_process_tree


def _send(conn: Connection, *parts):
    conn.send_bytes(json.dumps(parts, ensure_ascii=False).encode("utf-8"))


class _Parent:
    def __init__(self, conn: Connection):
        self.conn = conn
        self.lock = threading.Lock()

    def request(self, operation, *args):
        # 文件工具在线程池中同步调用，保证请求与回复一一对应。
        with self.lock:
            _send(self.conn, operation, *args)
            return json.loads(self.conn.recv_bytes())

    def track_edit(self, path: str) -> None:
        self.request("backup", path)


async def _run(parent, spec, prompt, job, session_id, plan_file, has_history):
    import subagents
    from agent.deps import AgentDeps
    from agent.file_state import ReadFileState

    if os.name != "nt":
        task = asyncio.current_task()
        if task is not None:
            # 让 run_agent_job 的 finally 有机会清理独立进程组中的命令。
            asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, task.cancel)
    subagents._parent_request = parent.request
    atype = subagents.AgentType(**spec)
    subagents._register(atype)
    async def launch_command(command: str) -> str:
        job_id, error = await asyncio.to_thread(parent.request, "shell", command)
        if error:
            raise RuntimeError(error)
        return job_id

    async def kill_background_job(job_id: str) -> bool:
        return await asyncio.to_thread(parent.request, "kill", job_id)

    deps = AgentDeps(
        launch_command=launch_command,
        kill_background_job=kill_background_job,
        read_file_state=ReadFileState(), tasks_store=None,
        job_registry=JobRegistry(session_id), plan_file=plan_file,
        file_history=parent if has_history else None,
    )
    await subagents.run_subagent(atype, prompt, job, deps)


def _worker(conn, spec, prompt, job, session_id, plan_file, has_history):
    if os.name != "nt":
        os.setsid()
    with conn:
        try:
            asyncio.run(_run(_Parent(conn), spec, prompt, job, session_id, plan_file, has_history))
        except Exception as exc:
            _send(conn, "error", f"{type(exc).__name__}: {exc}")
        else:
            _send(conn, "result", job.status, job.result)


async def _serve(conn, job, deps):
    import permissions
    import subagents

    while True:
        try:
            # 等模型响应期间不长期占用主进程的线程池。
            while not conn.poll():
                await asyncio.sleep(0.05)
            data = await asyncio.to_thread(conn.recv_bytes)
        except EOFError:
            raise RuntimeError("子进程未返回报告就退出了") from None
        op, *args = json.loads(data)
        if op == "result":
            return args
        if op == "error":
            raise RuntimeError(args[0])
        if op == "permissions":
            reply = (permissions.state.mode, list(permissions.state.session_allowed))
        elif op == "shell":
            try:
                shell_job = await deps.require_registry().spawn_shell(args[0])
                reply = (shell_job.id, None)
            except OSError as exc:
                reply = (None, str(exc))
        elif op == "kill":
            reply = deps.require_registry().kill(args[0])
        elif op == "backup" and deps.file_history is not None:
            deps.file_history.track_edit(args[0])
            reply = True
        elif op == "approve":
            reply = await subagents._request_user_approval(job, *args)
            if reply == "always":
                permissions.state.session_allowed.add(args[0])
        else:
            raise RuntimeError(f"未知子进程请求 {op}")
        conn.send_bytes(json.dumps(reply).encode())


async def run_in_process(atype, prompt: str, job: Job, deps) -> None:
    # 只传定义和任务数据，不传包含客户端、闭包和事件循环的 Agent 实例。
    spec = {f.name: getattr(atype, f.name) for f in dataclasses.fields(atype) if f.init}
    ctx = multiprocessing.get_context("spawn")
    conn, child = ctx.Pipe()
    proc = ctx.Process(
        target=_worker, name=job.id,
        args=(child, spec, prompt, dataclasses.replace(job, kill_func=None),
              deps.job_registry.session_id, deps.plan_file, deps.file_history is not None),
    )
    with conn:
        with child:
            proc.start()
        try:
            status, report = await _serve(conn, job, deps)
            while proc.is_alive():
                await asyncio.sleep(0.05)
            proc.join()
            if proc.exitcode != 0:
                raise RuntimeError(f"子进程退出码 {proc.exitcode}")
            job.result = report
            if status == "failed" and job.status == "running":
                job.status = "failed"
        finally:
            conn.close()
            if proc.is_alive():
                if os.name == "nt" and proc.pid is not None:
                    _kill_process_tree(proc.pid)
                else:
                    proc.terminate()
                await asyncio.to_thread(proc.join, 2)
                if proc.is_alive():
                    proc.kill()
                    await asyncio.to_thread(proc.join)
            proc.close()
