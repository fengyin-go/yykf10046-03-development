"""业务路由汇总：通用模块共用一套资源路由，遮蔽试算使用独立路由。"""
from __future__ import annotations

from app.routers import masking, resource

ROUTERS = [masking, resource]
