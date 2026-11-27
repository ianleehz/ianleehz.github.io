from fastapi import FastAPI, Depends, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
from typing import List
import os

from database import init_db, get_db, User, Machine, WashSession
from schemas import (
    UserCreate, UserOut, MachineOut,
    StartWashRequest, UnlockRequest, MessageResponse
)

app = FastAPI(title="校园洗衣机智能锁系统", version="0.1.0")

# 静态文件和模板
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "frontend"))


@app.on_event("startup")
def on_startup():
    init_db()
    # 初始化几台示例洗衣机
    db = next(get_db())
    if db.query(Machine).count() == 0:
        machines = [
            Machine(name="3号楼-2楼-01", location="3号楼2楼洗衣房", status="idle", is_locked=True),
            Machine(name="3号楼-2楼-02", location="3号楼2楼洗衣房", status="idle", is_locked=True),
            Machine(name="3号楼-2楼-03", location="3号楼2楼洗衣房", status="idle", is_locked=True),
            Machine(name="5号楼-1楼-01", location="5号楼1楼洗衣房", status="idle", is_locked=True),
            Machine(name="5号楼-1楼-02", location="5号楼1楼洗衣房", status="idle", is_locked=True),
        ]
        db.add_all(machines)
        db.commit()
    db.close()


# ==================== 页面 ====================

@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


# ==================== API ====================

@app.get("/api/machines", response_model=List[MachineOut])
def list_machines(db: Session = Depends(get_db)):
    machines = db.query(Machine).all()
    result = []
    for m in machines:
        user_name = None
        if m.current_user_id:
            user = db.query(User).filter(User.id == m.current_user_id).first()
            if user:
                user_name = user.name
        result.append(MachineOut(
            id=m.id,
            name=m.name,
            location=m.location,
            status=m.status,
            current_user_id=m.current_user_id,
            current_user_name=user_name,
            start_time=m.start_time,
            estimated_end=m.estimated_end,
            is_locked=m.is_locked
        ))
    return result


@app.post("/api/users", response_model=UserOut)
def create_user(user: UserCreate, db: Session = Depends(get_db)):
    existing = db.query(User).filter(User.student_id == user.student_id).first()
    if existing:
        return existing
    new_user = User(student_id=user.student_id, name=user.name)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return new_user


@app.get("/api/users/{student_id}", response_model=UserOut)
def get_user(student_id: str, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.student_id == student_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return user


@app.post("/api/machines/{machine_id}/start", response_model=MessageResponse)
def start_wash(machine_id: int, req: StartWashRequest, db: Session = Depends(get_db)):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="洗衣机不存在")
    if machine.status != "idle":
        raise HTTPException(status_code=400, detail=f"该机器当前状态为 {machine.status}，无法开始使用")

    # 查找或创建用户
    user = db.query(User).filter(User.student_id == req.student_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在，请先注册")

    now = datetime.utcnow()
    machine.status = "washing"
    machine.current_user_id = user.id
    machine.start_time = now
    machine.estimated_end = now + timedelta(minutes=req.duration_minutes)
    machine.is_locked = True

    session = WashSession(machine_id=machine.id, user_id=user.id, start_time=now)
    db.add(session)
    db.commit()

    return MessageResponse(success=True, message=f"已开始使用 {machine.name}，预计 {req.duration_minutes} 分钟后完成")


@app.post("/api/machines/{machine_id}/unlock", response_model=MessageResponse)
def unlock_machine(machine_id: int, req: UnlockRequest, db: Session = Depends(get_db)):
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="洗衣机不存在")

    user = db.query(User).filter(User.student_id == req.student_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    # 核心权限判断：只有当前使用者才能开锁
    if machine.current_user_id != user.id:
        return MessageResponse(
            success=False,
            message="权限不足：只有当前正在使用这台洗衣机的同学才能开锁"
        )

    if machine.status not in ("washing", "waiting_pickup"):
        return MessageResponse(success=False, message="当前机器状态不允许开锁")

    # 执行开锁（这里先模拟，后面接真实硬件）
    machine.is_locked = False

    # 记录开锁次数
    session = db.query(WashSession).filter(
        WashSession.machine_id == machine_id,
        WashSession.user_id == user.id,
        WashSession.end_time.is_(None)
    ).first()
    if session:
        session.unlock_count += 1

    db.commit()

    return MessageResponse(success=True, message=f"开锁成功！门锁已打开（模拟）")


@app.post("/api/machines/{machine_id}/finish", response_model=MessageResponse)
def finish_wash(machine_id: int, req: UnlockRequest, db: Session = Depends(get_db)):
    """取完衣服后结束使用，释放机器"""
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="洗衣机不存在")

    user = db.query(User).filter(User.student_id == req.student_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")

    if machine.current_user_id != user.id:
        return MessageResponse(success=False, message="只有当前使用者才能结束使用")

    # 结束会话
    session = db.query(WashSession).filter(
        WashSession.machine_id == machine_id,
        WashSession.user_id == user.id,
        WashSession.end_time.is_(None)
    ).first()
    if session:
        session.end_time = datetime.utcnow()

    machine.status = "idle"
    machine.current_user_id = None
    machine.start_time = None
    machine.estimated_end = None
    machine.is_locked = True

    db.commit()
    return MessageResponse(success=True, message=f"{machine.name} 已释放，感谢使用")


@app.post("/api/machines/{machine_id}/lock", response_model=MessageResponse)
def lock_machine(machine_id: int, db: Session = Depends(get_db)):
    """重新上锁（取完衣服后或超时）"""
    machine = db.query(Machine).filter(Machine.id == machine_id).first()
    if not machine:
        raise HTTPException(status_code=404, detail="洗衣机不存在")
    machine.is_locked = True
    db.commit()
    return MessageResponse(success=True, message="已重新上锁")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
