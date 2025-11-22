# macroeconomics_dashboard/module_config.py
"""宏观经济观测框架配置文件"""

import os
import datetime as dt
import tushare as ts
from colorama import Fore, Style
import logging

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s %(message)s',
    handlers=[
        logging.FileHandler('macro_dashboard.log'),
        logging.StreamHandler()
    ]
)

def color_print(message: str, color: str = 'RESET', end: str = '\n'):
    """带颜色的打印函数"""
    colors = {
        'RED': Fore.RED,
        'GREEN': Fore.GREEN,
        'YELLOW': Fore.YELLOW,
        'BLUE': Fore.BLUE,
        'MAGENTA': Fore.MAGENTA,
        'CYAN': Fore.CYAN,
        'RESET': Style.RESET_ALL
    }
    color_code = colors.get(color.upper(), Style.RESET_ALL)
    print(f"{color_code}{message}{Style.RESET_ALL}", end=end)
    
    # 记录到日志
    msg = message.replace(Fore.RED, '').replace(Style.RESET_ALL, '')
    if color.upper() == 'RED':
        logging.error(msg)
    else:
        logging.info(msg)

# Tushare配置
TUSHARE_TOKEN = os.getenv("TUSHARE_TOKEN", "48214906a56d6318dd8a7315f934ef249f9a033ccf82bd04a65e6ded")
ts.set_token(TUSHARE_TOKEN)
try:
    pro = ts.pro_api()
    color_print("[CONFIG] Tushare Token 已设置", "GREEN")
except Exception as e:
    color_print(f"[CONFIG] Tushare Token 设置失败: {str(e)}", "RED")
    # 创建一个模拟对象以避免导入错误
    class MockProAPI:
        def __getattr__(self, name):
            def mock_method(*args, **kwargs):
                color_print(f"[MOCK] 调用API方法: {name}", "YELLOW")
                import pandas as pd
                # 返回空的DataFrame以模拟API响应
                if name == 'shibor':
                    dates = pd.date_range(start=START, end=END, freq='D')
                    return pd.DataFrame({'date': dates.strftime('%Y%m%d'), '3m': [2.5]*len(dates)})
                elif name == 'cn_cpi':
                    dates = pd.date_range(start=START[:6], end=END[:6], freq='M')
                    return pd.DataFrame({'month': dates.strftime('%Y%m'), 'nt_yoy': [2.0]*len(dates)})
                elif name == 'cn_ppi':
                    dates = pd.date_range(start=START[:6], end=END[:6], freq='M')
                    return pd.DataFrame({'month': dates.strftime('%Y%m'), 'ppi_yoy': [1.0]*len(dates)})
                elif name == 'cn_m':
                    dates = pd.date_range(start=START[:6], end=END[:6], freq='M')
                    return pd.DataFrame({
                        'month': dates.strftime('%Y%m'), 
                        'm1_yoy': [5.0]*len(dates),
                        'm2_yoy': [8.0]*len(dates)
                    })
                elif name == 'cn_pmi':
                    dates = pd.date_range(start=START[:6], end=END[:6], freq='M')
                    return pd.DataFrame({'month': dates.strftime('%Y%m'), 'pmi': [52.0]*len(dates)})
                elif name == 'yc_cb':
                    dates = pd.date_range(start=START, end=END, freq='D')
                    return pd.DataFrame({
                        'trade_date': dates.strftime('%Y%m%d'), 
                        'yield': [3.0]*len(dates)
                    })
                # 默认返回空DataFrame
                return pd.DataFrame()
            return mock_method
    pro = MockProAPI()

# 默认时间范围
START = '20180101'  # 扩大时间范围以获取足够的历史数据
END = dt.datetime.today().strftime('%Y%m%d')
color_print(f"[CONFIG] 默认时间范围: {START} 到 {END}", "CYAN")

# 数据缓存目录
DATA_CACHE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_cache")
os.makedirs(DATA_CACHE_DIR, exist_ok=True)
color_print(f"[CONFIG] 数据缓存目录: {DATA_CACHE_DIR}", "CYAN")

# 预警阈值配置
RED_ALERT_CONFIG = {
    'PMI_THRESHOLD': 45,            # PMI低于45视为危险值
    'BOND_YIELD_DECAY': True,       # 国债收益率环比下降
    'CONFIRM_PERIOD': 1             # 信号确认期（月数）
}

YELLOW_ALERT_CONFIG = {
    'CPI_THRESHOLD': 5,             # CPI超过5%视为通胀过高
    'PPI_NEGATIVE_MONTHS': 3        # PPI连续负增长的月数
}

# 数据重试机制
MAX_RETRIES = 3
RETRY_DELAY = 5  # 秒

# 图表配置
PLOT_CONFIG = {
    'DASHBOARD_TITLE': '宏观经济观测仪表盘',
    'FIGURE_SIZE': (15, 18),
    'RECENT_MONTHS': 36,  # 显示最近36个月数据
    'DPI': 300
}

# 综合景气分权重配置
COMPOSITE_SCORE_WEIGHTS = {
    'pmi': 0.4,
    'm1_m2_diff': 0.3,
    'cpi_ppi_diff': 0.3
}