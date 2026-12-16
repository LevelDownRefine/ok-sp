"""自动日常模块。未实现模块只暴露协议占位，不伪装为自动完成。"""

from src.daily_flow.modules.estate import EstateModule
from src.daily_flow.modules.unavailable import UnavailableModule

__all__ = ['EstateModule', 'UnavailableModule']
