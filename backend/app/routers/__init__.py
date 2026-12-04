"""业务路由汇总：通用资源路由 + 搬迁交割流程路由，由领域服务完成分派。"""
from app.routers import resource, workflow

# 流程路由包含多段固定路径，先注册可以避免任何动态路径抢先匹配。
ROUTERS = [workflow, resource]
