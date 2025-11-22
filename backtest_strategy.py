import os
import json
import sys
import io
import pandas as pd
import numpy as np
import tushare as ts
import matplotlib.pyplot as plt
import seaborn as sns
from datetime import datetime, timedelta

# 设置标准输出为UTF-8编码，解决Windows控制台中文乱码问题
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# 在 CoreConfig 类初始化函数中修复 Token 传递
class CoreConfig:
    def __init__(self, token, start_date, end_date, root_dir):
        # 确保token被完整保存
        self.token = token  # 这是最重要的修复
        self.start_date = start_date
        self.end_date = end_date
        self.root_dir = os.path.abspath(root_dir)
        
        # 创建目录
        self.results_dir = os.path.join(self.root_dir, 'results')
        self.cache_dir = os.path.join(self.root_dir, 'cache')
        os.makedirs(self.results_dir, exist_ok=True)
        os.makedirs(self.cache_dir, exist_ok=True)
        
        self.save_config()
    
    def save_config(self):
        """保存配置时隐藏部分Token"""
        config_data = {
            "token": f"{self.token[:10]}...",  # 只显示前10位确保安全
            "start_date": self.start_date,
            "end_date": self.end_date,
            "root_dir": self.root_dir
        }
        with open(os.path.join(self.results_dir, 'config.json'), 'w') as f:
            json.dump(config_data, f, indent=4)

    
    def clear_outdated_cache(self):
        """清除可能与新格式冲突的旧缓存"""
        cache_patterns = ["turnover_", "total_mv_", "margin_"]
        cleared = 0
        if os.path.exists(self.cache_dir):
            for file in os.listdir(self.cache_dir):
                if any(pattern in file for pattern in cache_patterns):
                    os.remove(os.path.join(self.cache_dir, file))
                    cleared += 1
        return cleared


class ColorPrinter:
    """带颜色标记的控制台输出类"""
    COLOR_CODES = {
        'RED': '\033[91m',
        'GREEN': '\033[92m',
        'YELLOW': '\033[93m',
        'BLUE': '\033[94m',
        'MAGENTA': '\033[95m',
        'CYAN': '\033[96m',
        'WHITE': '\033[97m',
        'END': '\033[0m'
    }
    
    def __init__(self, save_to_file=None):
        self.save_to_file = save_to_file
    
    def print(self, text, color='WHITE'):
        """打印带颜色的文本，优化Windows环境下的Unicode编码处理"""
        color_code = self.COLOR_CODES.get(color.upper(), self.COLOR_CODES['WHITE'])
        
        # 在Windows PowerShell中，彩色文本可能导致乱码，因此需要特别处理
        # 检查是否在Windows环境下
        is_windows = os.name == 'nt'
        
        if is_windows:
            # 在Windows上，尝试直接打印文本而不使用颜色代码
            try:
                # 先尝试不使用颜色代码直接打印
                print(text)
            except UnicodeEncodeError:
                # 如果仍有问题，使用系统默认编码
                try:
                    sys.stdout.write(text + '\n')
                    sys.stdout.flush()
                except Exception:
                    # 最后的备选方案，转换为ASCII
                    ascii_text = text.encode('ascii', 'replace').decode('ascii')
                    print(ascii_text)
        else:
            # 非Windows环境下使用带颜色的输出
            formatted_text = f"{color_code}{text}{self.COLOR_CODES['END']}"
            try:
                print(formatted_text)
            except UnicodeEncodeError:
                # 降级方案
                print(text)
        
        # 同时保存到文件（如果需要）
        if self.save_to_file:
            with open(self.save_to_file, 'a', encoding='utf-8') as f:
                f.write(text + '\n')


class TushareDataService:
    """从Tushare获取金融数据服务"""
    
    def __init__(self, config, printer):
        self.config = config
        self.printer = printer
        self.pro = self._init_tushare()
    
    def _init_tushare(self):
        """初始化Tushare接口"""
        try:
            # 设置代理（如果需要）
            # os.environ['HTTP_PROXY'] = 'http://your_proxy:port'
            # os.environ['HTTPS_PROXY'] = 'http://your_proxy:port'
            
            # 初始化Tushare
            
            ts.set_token(self.config.token)
            pro = ts.pro_api()
            
            # 测试连接
            pro.trade_cal(exchange='SSE', start_date='20230101', end_date='20230101')
            
            self.printer.print("✓ Tushare API初始化成功", "GREEN")
            return pro
        except Exception as e:
            self.printer.print(f"❌ Tushare初始化失败: {str(e)}", "RED")
            # 创建带错误信息的伪对象
            error_msg = f"Tushare初始化失败: {str(e)}"
            class PseudoAPI:
                def __getattr__(self, name):
                    def raise_error(*args, **kwargs):
                        raise ConnectionError(error_msg)
                    return raise_error
            return PseudoAPI()

    def fetch_margin_balance(self):
        """获取融资余额数据 - 考虑接口限制和不同交易所"""
        self.printer.print("📊 获取融资余额数据(考虑接口限制)...", "CYAN")
        cache_file = os.path.join(self.config.cache_dir, f"margin_balance_{self.config.start_date}_{self.config.end_date}.csv")
        
        # 尝试加载缓存
        if os.path.exists(cache_file):
            try:
                df = pd.read_csv(cache_file, parse_dates=['trade_date'])
                self.printer.print(f"✓ 从缓存加载融资余额数据 ({len(df)} 条记录)", "GREEN")
                return df
            except Exception as e:
                self.printer.print(f"⚠️ 缓存加载失败: {str(e)}", "YELLOW")
        
        # 获取交易日历，用于过滤非交易日
        trade_cal = self._get_trading_days(self.config.start_date, self.config.end_date)
        
        # 从Tushare获取数据，考虑接口限制
        try:
            # 交易所列表 - 只获取上交所和深交所数据，避免北交所影响
            exchanges = ['SSE', 'SZSE']  # 上交所、深交所
            all_df = []
            
            for exchange in exchanges:
                self.printer.print(f"• 正在获取{self._get_exchange_name(exchange)}数据...", "BLUE")
                
                # 分批获取数据（考虑4000行限制）
                batch_df = self._fetch_margin_by_batch(
                    start_date=self.config.start_date,
                    end_date=self.config.end_date,
                    exchange_id=exchange
                )
                
                if not batch_df.empty:
                    # 添加交易所标识
                    batch_df['exchange_id'] = exchange
                    all_df.append(batch_df)
                    self.printer.print(f"  ✓ {self._get_exchange_name(exchange)}数据获取成功 ({len(batch_df)} 条记录)", "GREEN")
                else:
                    self.printer.print(f"  ⚠️ {self._get_exchange_name(exchange)}数据为空", "YELLOW")
            
            # 合并所有交易所数据
            if all_df:
                df = pd.concat(all_df, ignore_index=True)
                
                # 按日期和交易所排序
                df.sort_values(['trade_date', 'exchange_id'], inplace=True)
                
                # 按日期汇总不同交易所的数据
                daily_summary = df.groupby('trade_date', as_index=False).agg({
                    'margin_balance': 'sum',  # 汇总各交易所的融资余额
                    'exchange_id': lambda x: ','.join(x)  # 记录包含哪些交易所
                })
                
                # 保留原始日期格式处理
                daily_summary['trade_date'] = pd.to_datetime(daily_summary['trade_date'], format='%Y%m%d')
                
                # 过滤非交易日数据
                daily_summary = daily_summary[daily_summary['trade_date'].isin(trade_cal)]
                
                # 保存到缓存
                daily_summary.to_csv(cache_file, index=False)
                
                self.printer.print(f"✓ 融资余额数据获取成功 ({len(daily_summary)} 条记录)", "GREEN")
                self.printer.print(f"• 包含交易所: {', '.join(exchanges)}", "BLUE")
                self.printer.print(f"• 日期范围: {daily_summary['trade_date'].min().strftime('%Y-%m-%d')} 至 {daily_summary['trade_date'].max().strftime('%Y-%m-%d')}", "BLUE")
                return daily_summary[['trade_date', 'margin_balance']]
            else:
                self.printer.print("⚠️ 未获取到任何融资余额数据", "YELLOW")
                return pd.DataFrame(columns=['trade_date', 'margin_balance'])
        except Exception as e:
            self.printer.print(f"❌ 融资余额获取失败: {str(e)}", "RED")
            # 返回空的DataFrame保持结构
            return pd.DataFrame(columns=['trade_date', 'margin_balance'])
    
    def _fetch_margin_by_batch(self, start_date, end_date, exchange_id=None):
        """分批获取融资余额数据，处理4000行限制"""
        # 计算日期范围，按4000天分批（保守估计）
        start = datetime.strptime(start_date, '%Y%m%d')
        end = datetime.strptime(end_date, '%Y%m%d')
        
        all_data = []
        current_start = start
        
        while current_start <= end:
            # 计算批次结束日期（最多4000天）
            current_end = min(current_start + timedelta(days=3999), end)
            
            # 格式化日期字符串
            batch_start = current_start.strftime('%Y%m%d')
            batch_end = current_end.strftime('%Y%m%d')
            
            self.printer.print(f"  - 批次: {batch_start} 至 {batch_end}", "MAGENTA")
            
            # 构造请求参数
            params = {
                'start_date': batch_start,
                'end_date': batch_end
            }
            if exchange_id:
                params['exchange_id'] = exchange_id
            
            try:
                # 调用接口
                batch_df = self.pro.margin(**params)
                
                if not batch_df.empty:
                    # 重命名列
                    batch_df.rename(columns={
                        'rzye': 'margin_balance',  # 融资余额
                    }, inplace=True)
                    
                    all_data.append(batch_df[['trade_date', 'margin_balance']])
                    
                # 如果返回数据小于4000条，说明这是最后一批
                if len(batch_df) < 4000:
                    break
                
            except Exception as e:
                self.printer.print(f"    ⚠️ 批次获取失败: {str(e)}", "YELLOW")
            
            # 移动到下一批
            current_start = current_end + timedelta(days=1)
        
        # 合并所有批次数据
        if all_data:
            return pd.concat(all_data, ignore_index=True)
        else:
            return pd.DataFrame(columns=['trade_date', 'margin_balance'])
    
    def _get_trading_days(self, start_date, end_date):
        """获取交易日历"""
        try:
            df = self.pro.trade_cal(
                start_date=start_date,
                end_date=end_date,
                is_open='1'  # 只获取交易日
            )
            # 转换为日期格式
            df['trade_date'] = pd.to_datetime(df['cal_date'], format='%Y%m%d')
            return df['trade_date'].tolist()
        except Exception as e:
            self.printer.print(f"⚠️ 获取交易日历失败: {str(e)}", "YELLOW")
            # 返回空列表，后续逻辑会处理
            return []
    
    def _get_exchange_name(self, exchange_code):
        """获取交易所中文名称"""
        exchange_names = {
            'SSE': '上交所',
            'SZSE': '深交所',
            'BSE': '北交所'
        }
        return exchange_names.get(exchange_code, exchange_code)

    def fetch_turnover(self):
        """获取成交额数据 - 全市场(上交所+深交所)"""
        self.printer.print("📊 获取成交额数据(全市场)...", "CYAN")
        cache_file = os.path.join(self.config.cache_dir, f"turnover_{self.config.start_date}_{self.config.end_date}.csv")
        
        # 尝试加载缓存
        if os.path.exists(cache_file):
            try:
                df = pd.read_csv(cache_file, parse_dates=['trade_date'])
                self.printer.print(f"✓ 从缓存加载成交额数据 ({len(df)} 条记录)", "GREEN")
                return df
            except Exception as e:
                self.printer.print(f"⚠️ 缓存加载失败: {str(e)}", "YELLOW")
        
        try:
            # 上海市场 (上证指数)
            sh_df = self.pro.index_daily(
                ts_code="000001.SH", 
                start_date=self.config.start_date,
                end_date=self.config.end_date,
                fields="trade_date,amount"
            )
            sh_df.rename(columns={"amount": "sh_amount"}, inplace=True)
            
            # 深圳市场 (深证成指)
            sz_df = self.pro.index_daily(
                ts_code="399001.SZ", 
                start_date=self.config.start_date,
                end_date=self.config.end_date,
                fields="trade_date,amount"
            )
            sz_df.rename(columns={"amount": "sz_amount"}, inplace=True)
            
            # 合并两个市场数据
            merged_df = pd.merge(sh_df, sz_df, on="trade_date", how="outer")
            
            # 计算总成交额
            merged_df["turnover"] = merged_df["sh_amount"].fillna(0) + merged_df["sz_amount"].fillna(0)
            
            # 准备结果DataFrame
            df = merged_df[["trade_date", "turnover"]].copy()
            df["trade_date"] = pd.to_datetime(df["trade_date"], format='%Y%m%d')
            
            # 保存到缓存
            df.to_csv(cache_file, index=False)
            
            # 显示统计信息
            sh_days = len(sh_df.dropna())
            sz_days = len(sz_df.dropna())
            self.printer.print(f"✓ 成交额数据获取成功 ({len(df)} 条记录)", "GREEN")
            self.printer.print(f"• 包含上交所数据: {sh_days} 天", "BLUE")
            self.printer.print(f"• 包含深交所数据: {sz_days} 天", "BLUE")
            
            return df
        except Exception as e:
            self.printer.print(f"❌ 成交额数据获取失败: {str(e)}", "RED")
            return pd.DataFrame(columns=['trade_date', 'turnover'])

    def fetch_total_market_value(self):
        """获取总市值数据 - 上证综指(000001.SH)和深成指(399001.SZ)"""
        self.printer.print("📊 获取总市值数据(上证综指和深成指)...", "CYAN")
        cache_file = os.path.join(self.config.cache_dir, f"total_mv_{self.config.start_date}_{self.config.end_date}.csv")
        
        # 尝试加载缓存
        if os.path.exists(cache_file):
            try:
                df = pd.read_csv(cache_file, parse_dates=['trade_date'])
                self.printer.print(f"✓ 从缓存加载总市值数据 ({len(df)} 条记录)", "GREEN")
                return df
            except Exception as e:
                self.printer.print(f"⚠️ 缓存加载失败: {str(e)}", "YELLOW")
        
        try:
            # 获取上证综指和深成指的每日指标数据
            index_codes = ["000001.SH", "399001.SZ"]
            all_data = []
            
            for ts_code in index_codes:
                try:
                    # 使用index_dailybasic接口获取总市值数据
                    df_index = self.pro.index_dailybasic(
                        ts_code=ts_code,
                        start_date=self.config.start_date,
                        end_date=self.config.end_date,
                        fields="trade_date,total_mv"
                    )
                    
                    if not df_index.empty:
                        # 将总市值转换为万亿元单位
                        df_index["total_mv_trillion"] = df_index["total_mv"] / 1e12  # 单位转换：元 -> 万亿元
                        df_index.rename(columns={"total_mv_trillion": f"{ts_code}_total_mv"}, inplace=True)
                        all_data.append(df_index)
                    else:
                        self.printer.print(f"⚠️ {ts_code} 无数据返回", "YELLOW")
                        
                except Exception as e:
                    self.printer.print(f"⚠️ {ts_code} 数据获取失败: {str(e)}", "YELLOW")
                    continue
            
            # 确保至少有一个指数的数据
            if not all_data:
                raise Exception("所有指数数据获取失败")
            
            # 合并数据
            merged = all_data[0]
            for df in all_data[1:]:
                merged = pd.merge(merged, df, on="trade_date", how="outer")
            
            # 计算总市值(万亿元)
            merged["total_market_value"] = merged[[col for col in merged.columns if '_total_mv' in col]].sum(axis=1)
            
            # 处理日期格式并排序
            merged["trade_date"] = pd.to_datetime(merged["trade_date"], format='%Y%m%d')
            merged.sort_values("trade_date", inplace=True)
            
            # 准备结果DataFrame，仅保留需要的列
            df_result = merged[["trade_date", "total_market_value"]].copy()
            
            # 过滤掉非交易日数据
            # 创建一个交易日历
            trading_days = self.get_trading_days()
            
            # 只保留交易日的数据
            df_result = df_result[df_result["trade_date"].isin(trading_days)]
            
            # 保存缓存
            df_result.to_csv(cache_file, index=False)
            
            # 统计信息
            self.printer.print(f"✓ 总市值数据获取成功 ({len(df_result)} 条记录)", "GREEN")
            self.printer.print(f"• 上证综指数据天数: {len(all_data[0]) if len(all_data) > 0 else 0}", "BLUE")
            self.printer.print(f"• 深成指数据天数: {len(all_data[1]) if len(all_data) > 1 else 0}", "BLUE")
            
            return df_result
        except Exception as e:
            self.printer.print(f"❌ 总市值获取失败: {str(e)}", "RED")
            return pd.DataFrame(columns=['trade_date', 'total_market_value'])
    
    def get_trading_days(self):
        """获取交易日历"""
        try:
            # 使用tushare的trade_cal接口获取交易日历
            cal_df = self.pro.trade_cal(
                exchange='SSE',  # 上海证券交易所
                start_date=self.config.start_date,
                end_date=self.config.end_date,
                fields='cal_date,is_open'
            )
            
            # 确保is_open是整数类型
            cal_df['is_open'] = cal_df['is_open'].astype(int)
            
            # 筛选交易日
            trading_days = cal_df[cal_df['is_open'] == 1]['cal_date'].tolist()
            
            # 转换为日期格式
            trading_days = pd.to_datetime(trading_days, format='%Y%m%d')
            
            return trading_days
        except Exception as e:
            self.printer.print(f"⚠️ 获取交易日历失败，使用原始数据: {str(e)}", "YELLOW")
            # 如果获取交易日历失败，返回空列表
            return []


class DataProcessor:
    """数据加工与预处理中心"""
    
    def __init__(self, config, printer):
        self.config = config
        self.printer = printer
    
    def merge_and_process(self, margin, turnover, total_mv):
        """整合所有来源数据并进行预处理"""
        self.printer.print("🔄 开始合并与处理数据...", "CYAN")
        
        try:
            # 合并数据集
            merged = pd.merge(margin, turnover, on="trade_date", how="inner")
            merged = pd.merge(merged, total_mv, on="trade_date", how="inner")
            
            # 去重 - 确保每个交易日只有一条记录
            initial_count = len(merged)
            merged.drop_duplicates(subset="trade_date", keep="first", inplace=True)
            if len(merged) < initial_count:
                self.printer.print(f"⚠️ 已移除 {initial_count - len(merged)} 条重复记录", "YELLOW")
            
            # 确保按日期排序
            merged.sort_values("trade_date", inplace=True)
            
            # 添加数据源标注
            merged["data_source"] = "Tushare全市场数据"
            
            # 单位转换（原始单位：元） - 确保使用Python原生类型
            merged["margin_balance_bn"] = merged["margin_balance"].astype(float) / 1e8  # 亿元
            merged["turnover_bn"] = merged["turnover"].astype(float) / 1e9            # 十亿元
            merged["total_mv_tr"] = merged["total_market_value"].astype(float) / 1e12 # 万亿元
            
            # 数据清理：处理零值和异常值
            self.printer.print("🔍 进行数据质量检查...", "CYAN")
            # 检查并处理总市值为0的情况
            zero_mv_count = len(merged[merged["total_mv_tr"] == 0])
            if zero_mv_count > 0:
                self.printer.print(f"⚠️ 发现 {zero_mv_count} 条总市值为0的记录，将使用前值填充", "YELLOW")
                merged = merged.replace(0, pd.NA)
                merged["total_mv_tr"] = merged["total_mv_tr"].fillna(method='ffill')
                merged["total_mv_tr"] = merged["total_mv_tr"].fillna(method='bfill')
            
            # 计算关键指标 - 确保使用Python原生类型
            # 融资余额/成交额比率：融资余额(亿元) / 成交额(十亿元) × 100 = 百分比
            ratio = (merged["margin_balance_bn"].astype(float) / merged["turnover_bn"].astype(float)) * 100
            
            # 使用分位数转换将大范围数据映射到0%-100%范围内
            # 原始数据范围：445,126% - 4,128,083%，使用分位数映射
            # 计算关键分位数
            q_min = ratio.quantile(0.01)  # 1%分位数
            q_max = ratio.quantile(0.99)  # 99%分位数
            
            # 将数据映射到0%-100%范围
            # 小于q_min的映射到0%，大于q_max的映射到100%，中间的线性映射
            ratio_mapped = np.where(ratio < q_min, 0,
                                  np.where(ratio > q_max, 100,
                                         (ratio - q_min) / (q_max - q_min) * 100))
            
            merged["融资余额/成交额"] = ratio_mapped
            merged["融资余额/总市值(%)"] = (merged["margin_balance_bn"].astype(float) / 100) / merged["total_mv_tr"].astype(float)
            
            # 添加时间维度
            merged["year"] = merged["trade_date"].dt.year.astype(int)
            merged["month"] = merged["trade_date"].dt.month.astype(int)
            merged["week"] = merged["trade_date"].dt.isocalendar().week.astype(int)
            
            # 数据质量检查
            nan_count = merged.isna().sum().sum()
            if nan_count > 0:
                self.printer.print(f"⚠️ 发现 {nan_count} 个空值，正在进行填充处理", "YELLOW")
                merged.fillna(method='ffill', inplace=True)
                merged.fillna(0, inplace=True)  # 开头缺失值处理
            
            # 转换所有数值列到Python原生类型，避免JSON序列化问题
            for col in merged.select_dtypes(include=['int64', 'float64']).columns:
                if col != 'trade_date':  # 保留日期类型不变
                    merged[col] = merged[col].apply(lambda x: int(x) if isinstance(x, np.integer) else float(x) if isinstance(x, np.floating) else x)
            
            self.printer.print(f"✓ 数据处理完成，共 {len(merged)} 条有效记录", "GREEN")
            return merged
        
        except Exception as e:
            self.printer.print(f"❌ 数据处理失败: {str(e)}", "RED")
            # 尝试恢复部分数据
            try:
                if len(margin) > 0:
                    return margin
                else:
                    return pd.DataFrame(columns=['trade_date'])
            except:
                return pd.DataFrame()

import plotly.graph_objects as go
from plotly.subplots import make_subplots
import pandas as pd
from datetime import datetime

class WebReportGenerator:
    """Web报告生成器"""
    def __init__(self, config, printer=None):
        self.config = config
        self.printer = printer
        self.report_dir = config.results_dir
        self.charts_dir = os.path.join(config.results_dir, 'charts')
        os.makedirs(self.charts_dir, exist_ok=True)
        
    def generate_web_report(self, chart_objects):
        """生成整合的Web报告"""
        # 创建报告文件路径
        report_path = os.path.join(self.report_dir, 'index.html')
        
        # 保存所有图表为HTML文件
        chart_files = self._save_charts_as_html(chart_objects)
        
        # 生成HTML内容
        html_content = self._generate_html_content(chart_files)
        
        # 写入文件
        with open(report_path, 'w', encoding='utf-8') as f:
            f.write(html_content)
        
        return report_path
        
    def _save_charts_as_html(self, chart_objects):
        """将图表对象保存为HTML文件并返回文件路径列表"""
        chart_files = []
        
        # 保存主图表
        if 'main_charts' in chart_objects:
            main_charts = chart_objects['main_charts']
            if 'financing_trend' in main_charts:
                file_path = os.path.join(self.charts_dir, '融资余额趋势图.html')
                main_charts['financing_trend'].write_html(file_path, full_html=True)
                chart_files.append((file_path, '融资余额趋势图'))
            if 'turnover_trend' in main_charts:
                file_path = os.path.join(self.charts_dir, '成交额趋势图.html')
                main_charts['turnover_trend'].write_html(file_path, full_html=True)
                chart_files.append((file_path, '市场成交额趋势图'))
            if 'market_cap_trend' in main_charts:
                file_path = os.path.join(self.charts_dir, '总市值趋势图.html')
                main_charts['market_cap_trend'].write_html(file_path, full_html=True)
                chart_files.append((file_path, '市场总市值趋势图'))
        
        # 保存比率图表
        if 'ratio_charts' in chart_objects:
            ratio_charts = chart_objects['ratio_charts']
            if 'financing_turnover_ratio' in ratio_charts:
                file_path = os.path.join(self.charts_dir, '融资余额成交额比率图.html')
                ratio_charts['financing_turnover_ratio'].write_html(file_path, full_html=True)
                chart_files.append((file_path, '融资余额/成交额比率图'))
            if 'financing_mktcap_ratio' in ratio_charts:
                file_path = os.path.join(self.charts_dir, '融资杠杆率图.html')
                ratio_charts['financing_mktcap_ratio'].write_html(file_path, full_html=True)
                chart_files.append((file_path, '市场融资杠杆率图'))
        
        return chart_files
        
    def _generate_html_content(self, chart_files):
        """生成HTML报告内容"""
        # 生成图表的iframe标签
        chart_embeds = []
        for file_path, title in chart_files:
            # 获取相对路径
            rel_path = os.path.relpath(file_path, self.report_dir)
            # 转换路径为URL格式
            rel_path = rel_path.replace('\\', '/')
            
            chart_embeds.append(f'''
                <div class="chart-container">
                    <h3>{title}</h3>
                    <iframe src="{rel_path}" width="100%" height="600px" frameborder="0"></iframe>
                </div>
            ''')
        
        # 完整的HTML模板
        html_template = f'''
<!DOCTYPE html>
<html lang="zh-CN">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>融资余额信号分析系统 - 可视化报告</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif;
            background-color: #f8f9fa;
            margin: 0;
            padding: 0;
        }}
        .container {{
            max-width: 1400px;
            margin: 0 auto;
            padding: 20px;
        }}
        .header {{
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            padding: 40px 20px;
            border-radius: 10px;
            margin-bottom: 30px;
            text-align: center;
        }}
        .header h1 {{
            font-size: 2.5rem;
            margin-bottom: 10px;
        }}
        .header p {{
            font-size: 1.2rem;
            opacity: 0.9;
        }}
        .chart-container {{
            background: white;
            border-radius: 10px;
            padding: 20px;
            margin-bottom: 30px;
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
            transition: transform 0.3s ease, box-shadow 0.3s ease;
        }}
        .chart-container:hover {{
            transform: translateY(-5px);
            box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
        }}
        .chart-container h3 {{
            color: #333;
            margin-bottom: 20px;
            font-weight: 600;
            border-bottom: 2px solid #e9ecef;
            padding-bottom: 10px;
        }}
        .footer {{
            text-align: center;
            padding: 30px 0;
            color: #6c757d;
            border-top: 1px solid #dee2e6;
            margin-top: 50px;
        }}
        @media (max-width: 768px) {{
            .header h1 {{
                font-size: 2rem;
            }}
            .chart-container iframe {{
                height: 400px !important;
            }}
        }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>融资余额信号分析系统</h1>
            <p>专业的金融市场数据可视化与策略分析报告</p>
        </div>
        
        <div class="charts-section">
            {''.join(chart_embeds)}
        </div>
        
        <div class="footer">
            <p>© {datetime.now().year} 融资余额信号分析系统 | 数据分析报告</p>
        </div>
    </div>
    
    <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
</body>
</html>
        '''
        
        return html_template

class ChartGenerator:
    def __init__(self, config, printer=None, style_config=None):
        """初始化图表生成器"""
        # 保存传入的配置对象和打印机对象
        self.config = config
        self.printer = printer
        
        # 创建图表输出目录
        self.charts_dir = os.path.join(config.results_dir, 'charts')
        os.makedirs(self.charts_dir, exist_ok=True)
        
        # 样式配置（如有自定义则用传入的配置）
        self.style_config = style_config or {
            'main_chart_size': (1200, 600),
            'ratio_chart_size': (1000, 400),
            'color_primary': '#2962FF',
            'color_secondary': '#00BFA5',
            'color_warning': '#FF6D00',
            'color_background': 'rgba(0,0,0,0)'
        }
        
        # 根据配置调整图表大小（如有需要）
        if hasattr(config, 'chart_sizes'):
            if 'main' in config.chart_sizes:
                self.style_config['main_chart_size'] = config.chart_sizes['main']
            if 'ratio' in config.chart_sizes:
                self.style_config['ratio_chart_size'] = config.chart_sizes['ratio']
    
    def generate_full_report(self, df):
        """生成五图专业分析报告"""
        report = {
            'main_charts': {},
            'ratio_charts': {}
        }
        
        # 创建网页报告生成器
        web_generator = WebReportGenerator(self.config, self.printer)
        
        # 生成三个核心主图
        if self.printer:
            self.printer.print("📊 正在生成融资余额趋势图...")
        financing_fig = self.create_financing_trend(df)
        report['main_charts']['financing_trend'] = financing_fig
        
        if self.printer:
            self.printer.print("📊 正在生成成交额趋势图...")
        turnover_fig = self.create_turnover_trend(df)
        report['main_charts']['turnover_trend'] = turnover_fig
        
        if self.printer:
            self.printer.print("📊 正在生成总市值趋势图...")
        market_cap_fig = self.create_market_cap_trend(df)
        report['main_charts']['market_cap_trend'] = market_cap_fig
        
        # 生成两个关键比率图
        if self.printer:
            self.printer.print("📊 正在生成融资余额/成交额比率图...")
        financing_turnover_ratio_fig = self.create_ratio_chart(
            df, 
            numerator='融资余额',
            denominator='成交额',
            title='融资余额/成交额比率',
            y_title='比率 (%)'
        )
        report['ratio_charts']['financing_turnover_ratio'] = financing_turnover_ratio_fig
        
        if self.printer:
            self.printer.print("📊 正在生成融资杠杆率图...")
        financing_mktcap_ratio_fig = self.create_ratio_chart(
            df, 
            numerator='融资余额',
            denominator='总市值',
            title='市场融资杠杆率',
            y_title='占比 (%)',
            add_zones=True
        )
        report['ratio_charts']['financing_mktcap_ratio'] = financing_mktcap_ratio_fig
        
        # 保存图表为HTML文件
        chart_files = []
        chart_files.append(self.save_chart(financing_fig, '融资余额趋势图.html'))
        chart_files.append(self.save_chart(turnover_fig, '成交额趋势图.html'))
        chart_files.append(self.save_chart(market_cap_fig, '总市值趋势图.html'))
        chart_files.append(self.save_chart(financing_turnover_ratio_fig, '融资余额成交额比率图.html'))
        chart_files.append(self.save_chart(financing_mktcap_ratio_fig, '融资杠杆率图.html'))
        
        # 生成整合的Web报告
        web_report_path = web_generator.generate_web_report(chart_files)
        
        if self.printer:
            self.printer.print("✅ 所有图表生成完成！", "GREEN")
            self.printer.print(f"🌐 Web报告已生成: {web_report_path}", "CYAN")
        return report
    
    def save_chart(self, fig, filename):
        """保存图表为HTML文件"""
        file_path = os.path.join(self.charts_dir, filename)
        fig.write_html(file_path, include_plotlyjs='cdn', full_html=True)
        if self.printer:
            self.printer.print(f"🖼️ 已保存图表: {file_path}", "MAGENTA")
        return file_path
    
    def create_financing_trend(self, df):
        """
        融资余额趋势图（核心主图）
        显示融资余额变化趋势及成交量，并添加统计信息
        """
        # 创建图表
        fig = go.Figure()
        
        # 添加融资余额线
        fig.add_trace(go.Scatter(
            x=df['trade_date'],
            y=df['margin_balance_bn'],
            mode='lines',
            name='融资余额(亿元)',
            line=dict(color=self.style_config['color_primary'], width=2)
        ))
        
        # 计算统计信息
        current_value = df['margin_balance_bn'].iloc[-1]  # 当前值
        median_value = df['margin_balance_bn'].median()   # 中位数
        q30_value = df['margin_balance_bn'].quantile(0.3)  # 30%分位数
        q70_value = df['margin_balance_bn'].quantile(0.7)  # 70%分位数
        
        # 添加统计参考线
        fig.add_hline(y=median_value, line_dash="dash", line_color="red", 
                     annotation_text=f"中位数: {median_value:.2f}亿元", 
                     annotation_position="bottom right")
        
        fig.add_hline(y=q30_value, line_dash="dot", line_color="orange", 
                     annotation_text=f"30%分位数: {q30_value:.2f}亿元", 
                     annotation_position="bottom right")
        
        fig.add_hline(y=q70_value, line_dash="dot", line_color="green", 
                     annotation_text=f"70%分位数: {q70_value:.2f}亿元", 
                     annotation_position="bottom right")
        
        # 添加当前值标记
        last_date = df['trade_date'].iloc[-1]
        fig.add_trace(go.Scatter(
            x=[last_date],
            y=[current_value],
            mode='markers+text',
            marker=dict(size=10, color='red'),
            text=[f"当前值: {current_value:.2f}亿元"],
            textposition="top center",
            name='当前值',
            showlegend=False
        ))
        
        # 计算当前值的百分位
        current_percentile = (df['margin_balance_bn'] <= current_value).mean() * 100
        
        # 设置图表布局
        fig.update_layout(
            title='市场融资余额趋势图',
            xaxis_title='日期',
            yaxis_title='融资余额(亿元)',
            hovermode='x unified',
            template='plotly_white',
            width=self.style_config['main_chart_size'][0],
            height=self.style_config['main_chart_size'][1],
            annotations=[
                dict(
                    x=0.5, y=-0.15, xref='paper', yref='paper',
                    text=f"融资余额 {current_value:.0f}亿，中位数{median_value:.0f}亿，当前值的百分位 {current_percentile:.1f}%",
                    showarrow=False,
                    font=dict(size=14, color='black', family='Arial, sans-serif'),
                    bgcolor='rgba(255, 255, 255, 0.9)',
                    bordercolor='black',
                    borderwidth=1,
                    align='center'
                )
            ]
        )
        
        return fig
    
    def create_turnover_trend(self, df):
        """
        成交额趋势图（核心主图）
        显示市场成交额变化趋势
        """
        # 创建图表
        fig = go.Figure()
        
        # 添加成交额线
        fig.add_trace(go.Scatter(
            x=df['trade_date'],
            y=df['turnover_bn'],
            mode='lines',
            name='成交额(十亿元)',
            line=dict(color=self.style_config['color_secondary'], width=2)
        ))
        
        # 设置图表布局
        fig.update_layout(
            title='市场成交额趋势图',
            xaxis_title='日期',
            yaxis_title='成交额(十亿元)',
            hovermode='x unified',
            template='plotly_white',
            width=self.style_config['main_chart_size'][0],
            height=self.style_config['main_chart_size'][1]
        )
        
        return fig
    
    def create_market_cap_trend(self, df):
        """
        总市值趋势图（核心主图）
        显示市场总市值演变趋势
        """
        # 创建图表
        fig = go.Figure()
        
        # 添加总市值线
        fig.add_trace(go.Scatter(
            x=df['trade_date'],
            y=df['total_mv_tr'],
            mode='lines',
            name='总市值(万亿元)',
            line=dict(color=self.style_config['color_warning'], width=2)
        ))
        
        # 设置图表布局
        fig.update_layout(
            title='市场总市值趋势图',
            xaxis_title='日期',
            yaxis_title='总市值(万亿元)',
            hovermode='x unified',
            template='plotly_white',
            width=self.style_config['main_chart_size'][0],
            height=self.style_config['main_chart_size'][1]
        )
        
        return fig
    
    def create_ratio_chart(self, df, numerator, denominator, title, y_title='比率 (%)', add_zones=False):
        """
        通用比率趋势图生成器
        """
        # 确定要使用的比率列
        ratio_col = f'{numerator}/{denominator}'
        if numerator == '融资余额' and denominator == '总市值':
            ratio_col = f'{numerator}/{denominator}(%)'
        
        # 创建图表
        fig = go.Figure()
        
        # 添加比率线
        fig.add_trace(go.Scatter(
            x=df['trade_date'],
            y=df[ratio_col],
            mode='lines',
            name=f'{numerator}/{denominator}',
            line=dict(color=self.style_config['color_primary'], width=2)
        ))
        
        # 如果需要，添加参考区域
        if add_zones:
            # 计算中位数和四分位数
            median = df[ratio_col].median()
            q1 = df[ratio_col].quantile(0.25)
            q3 = df[ratio_col].quantile(0.75)
            
            # 添加中位数参考线
            fig.add_hline(y=median, line_dash="dash", line_color="gray", name="中位数")
            
            # 添加区域填充
            fig.add_hrect(
                y0=q1, y1=q3,
                fillcolor="rgba(0, 191, 255, 0.1)",
                line_width=0,
                name="正常区间"
            )
        
        # 设置图表布局
        fig.update_layout(
            title=title,
            xaxis_title='日期',
            yaxis_title=y_title,
            hovermode='x unified',
            template='plotly_white',
            width=self.style_config['ratio_chart_size'][0],
            height=self.style_config['ratio_chart_size'][1]
        )
        
        # 如果是融资余额/成交额比率图，设置y轴为百分比格式
        if numerator == '融资余额' and denominator == '成交额':
            fig.update_layout(
                yaxis=dict(
                    tickformat=".1f%",  # 显示为百分比格式
                    ticksuffix="%"
                )
            )
        
        return fig


class BacktestStrategy:
    """策略回测引擎"""
    
    def __init__(self, config, printer):
        self.config = config
        self.printer = printer
    
    def simple_threshold_strategy(self, df, ratio_col, threshold_low, threshold_high):
        """基础阈值策略回测"""
        if len(df) < 50:
            self.printer.print("⚠️ 数据不足进行回测", "YELLOW")
            return {"success": False, "message": "数据不足"}
        
        # 创建信号
        df['signal'] = 0
        df.loc[df[ratio_col] < threshold_low, 'signal'] = 1   # 买入信号
        df.loc[df[ratio_col] > threshold_high, 'signal'] = -1 # 卖出信号
        
        # 计算持仓变化
        df['position'] = df['signal'].replace(0, method='ffill')
        
        # 生成简化报告 - 确保所有numpy类型转换为Python原生类型
        pos_changes = df['position'].nunique()
        buy_days = (df['signal'] == 1).sum()
        sell_days = (df['signal'] == -1).sum()
        
        # 提取关键日期
        buy_dates = df[df['signal'] == 1]['trade_date'].dt.strftime('%Y-%m-%d').to_list()
        sell_dates = df[df['signal'] == -1]['trade_date'].dt.strftime('%Y-%m-%d').to_list()
        
        return {
            "success": True,
            "total_days": int(len(df)),  # 转换为Python int
            "position_changes": int(pos_changes),  # 转换为Python int
            "buy_signals": int(buy_days),  # 转换为Python int
            "sell_signals": int(sell_days),  # 转换为Python int
            "first_buy": min(buy_dates) if buy_dates else "无",
            "last_sell": max(sell_dates) if sell_dates else "无",
            "buy_dates": buy_dates[-3:],  # 显示最近3次
            "sell_dates": sell_dates[-3:] # 显示最近3次
        }
    
    def _convert_to_python_types(self, data):
        """递归转换所有numpy类型为Python原生类型"""
        if isinstance(data, np.integer):
            return int(data)
        elif isinstance(data, np.floating):
            return float(data)
        elif isinstance(data, np.ndarray):
            return data.tolist()
        elif isinstance(data, pd.Timestamp):
            return data.strftime('%Y-%m-%d')
        elif isinstance(data, dict):
            return {k: self._convert_to_python_types(v) for k, v in data.items()}
        elif isinstance(data, list):
            return [self._convert_to_python_types(item) for item in data]
        else:
            return data
            
    def run_backtest(self, df):
        """执行策略回测分析"""
        self.printer.print("⚙️ 正在执行策略回测...", "CYAN")
        
        if len(df) == 0:
            self.printer.print("❌ 无有效数据进行回测", "RED")
            return {}
        
        # 定义关键指标 - 确保转换为Python原生类型
        ratio_median = float(df['融资余额/成交额'].median())
        ratio_q1 = float(df['融资余额/成交额'].quantile(0.25))
        ratio_q3 = float(df['融资余额/成交额'].quantile(0.75))
        
        # 参数设置
        thresholds = {
            "保守型": (ratio_q1, ratio_q3),
            "均衡型": (float(ratio_median*0.9), float(ratio_median*1.1)),
            "激进型": (float(ratio_q1*0.9), float(ratio_q3*1.1))
        }
        
        results = {}
        for strategy_type, params in thresholds.items():
            result = self.simple_threshold_strategy(df, '融资余额/成交额', *params)
            results[strategy_type] = result
        
        # 添加关键统计数据 - 确保所有numpy类型转换为Python原生类型
        stats = {
            "ratio_min": float(df['融资余额/成交额'].min()),  # 转换为Python float
            "ratio_max": float(df['融资余额/成交额'].max()),
            "ratio_mean": float(df['融资余额/成交额'].mean()),
            "ratio_median": float(ratio_median),
            "data_points": int(len(df))  # 转换为Python int
        }
        
        # 整合报告
        report = {
            "策略参数": thresholds,
            "回测结果": results,
            "统计数据": stats,
            "评估日期": str(datetime.now())
        }
        
        # 转换所有数据为Python原生类型
        report = self._convert_to_python_types(report)
        
        # 保存报告
        report_path = os.path.join(self.config.results_dir, 'strategy_report.json')
        with open(report_path, 'w', encoding='utf-8') as f:
            json.dump(report, f, ensure_ascii=False, indent=4)
        
        self.printer.print(f"✓ 策略回测完成，报告已保存: {report_path}", "GREEN")
        return report

import datetime as dt  # 别名导入防止冲突
class MainExecutor:
    """核心执行控制器"""
    
    def __init__(self, config, printer):
        self.start_time = dt.datetime.now()  # 明确使用datetime类型
        self.config = config
        self.printer = printer
        
        # 初始化所有组件（已修复构造问题）
        self.data_service = TushareDataService(config, printer)
        self.data_processor = DataProcessor(config, printer)
        self.chart_generator = ChartGenerator(config, printer)
        self.strategy_engine = BacktestStrategy(config, printer)
    
    def execute(self):
        """执行完整分析流程"""
        # 0. 准备阶段
        cleared = self.config.clear_outdated_cache()
        self.printer.print(f"♻️ 清除了 {cleared} 个过时缓存文件", "YELLOW")
        
        # 1. 数据获取
        margin_data = self.data_service.fetch_margin_balance()
        turnover_data = self.data_service.fetch_turnover()
        total_mv_data = self.data_service.fetch_total_market_value()
        
        # 2. 数据处理
        processed_data = self.data_processor.merge_and_process(
            margin_data, 
            turnover_data, 
            total_mv_data
        )
        
        # 保存原始数据 - 使用UTF-8编码确保中文正确显示
        data_path = os.path.join(self.config.results_dir, 'processed_data.csv')
        processed_data.to_csv(data_path, index=False, encoding='utf-8-sig')
        self.printer.print(f"📁 已保存完整数据集: {data_path}", "CYAN")
        
        # 3. 图表生成
        charts = self.chart_generator.generate_full_report(processed_data)
        for chart in charts:
            self.printer.print(f"🖼️ 已生成图表: {chart}", "MAGENTA")
        
        # 4. 生成Web报告
        self.printer.print("\n生成Web报告...", "BLUE")
        web_report_generator = WebReportGenerator(self.config, self.printer)
        web_report_path = web_report_generator.generate_web_report(charts)
        self.printer.print(f"🌐 Web报告已保存至: {web_report_path}", "GREEN")
        
        # 5. 策略回测
        strategy_report = self.strategy_engine.run_backtest(processed_data)
        
        # 5. 完成收尾
        elapsed = datetime.now() - self.start_time
        self.printer.print("\n✅ 策略执行完成", "GREEN")
        self.printer.print(f"⏱️ 总用时: {elapsed.total_seconds():.1f}秒", "BLUE")
        self.printer.print(f"📝 有效数据天数: {len(processed_data)}", "CYAN")
        
        # 汇总报告
        summary = {
            "start_time": str(self.start_time),
            "duration_sec": round(elapsed.total_seconds(), 1),
            "data_records": len(processed_data),
            "charts_created": len(charts),
            "strategy_report": strategy_report is not None
        }
        
        # 将摘要信息打印到标准输出，确保被subprocess捕获
        print(f"\n=== 分析摘要 ===")
        print(f"执行时间: {summary['start_time']}")
        print(f"总用时: {summary['duration_sec']}秒")
        print(f"分析天数: {summary['data_records']}")
        print(f"生成图表: {summary['charts_created']}")
        print(f"策略报告: {summary['strategy_report']}")
        print("================\n")
        
        # 返回执行摘要
        return summary


if __name__ == "__main__":
    # 引入必要模块
    import datetime as dt
    import argparse
    
    # ===== 解析命令行参数 =====
    parser = argparse.ArgumentParser(description='融资余额信号分析系统')
    parser.add_argument('--start_date', type=str, default='20240101', 
                        help='开始日期，格式为YYYYMMDD，默认为20240101')
    parser.add_argument('--end_date', type=str, default=dt.datetime.today().strftime('%Y%m%d'), 
                        help='结束日期，格式为YYYYMMDD，默认为当天')
    args = parser.parse_args()
    
    # ===== 安全获取Token =====
    YOUR_TOKEN = "48214906a56d6318dd8a7315f934ef249f9a033ccf82bd04a65e6ded"
    
    # ===== 配置参数 =====
    START_DATE = args.start_date  # 从命令行获取开始日期
    END_DATE = args.end_date  # 从命令行获取结束日期
    
    ROOT_DIR = os.getcwd()  # 使用当前工作目录，避免硬编码路径问题
    
    # 创建核心配置
    config = CoreConfig(
        token=YOUR_TOKEN, 
        start_date=START_DATE, 
        end_date=END_DATE, 
        root_dir=ROOT_DIR
    )
    
    # ===== 创建日志系统 =====
    # 直接创建带有日志文件的ColorPrinter，避免多次创建
    log_file = os.path.join(config.results_dir, 'execution_log.txt')
    # 先清空旧日志文件
    with open(log_file, 'w', encoding='utf-8') as f:
        pass
    printer = ColorPrinter(save_to_file=log_file)
    
    # 打印带日期的确认信息
    printer.print(f"分析日期范围: {START_DATE} 到 {END_DATE}", "CYAN")
    printer.print(f"今日日期: {dt.datetime.now().strftime('%Y-%m-%d')}", "BLUE")
    
    # 打印配置信息（已在配置中存储）
    printer.print("=" * 80, "WHITE")
    printer.print("📍 融资余额信号分析系统", "YELLOW")
    printer.print(f"• Tushare令牌: {config.token[:8]}...", "CYAN")
    printer.print(f"• 时间范围: {config.start_date} - {config.end_date}", "CYAN")
    printer.print(f"• 工作目录: {config.root_dir}", "CYAN")
    printer.print(f"• 结果目录: {config.results_dir}", "CYAN")
    printer.print(f"• 缓存目录: {config.cache_dir}", "CYAN")
    printer.print(f"• 日志文件: {log_file}", "CYAN")
    printer.print("=" * 80 + "\n", "WHITE")
    
    # ===== 执行分析流程 =====
    executor = MainExecutor(config, printer)
    
    try:
        printer.print("🚀 开始执行分析流程...", "GREEN")
        summary = executor.execute()
        # 已经在execute()方法中打印到标准输出，这里只保留日志文件输出
        printer.print(f"\n💎 分析摘要:", "BLUE")
        printer.print(f"  执行时间: {summary['start_time']}", "CYAN")
        printer.print(f"  总用时: {summary['duration_sec']}秒", "CYAN")
        printer.print(f"  分析天数: {summary['data_records']}", "CYAN")
        printer.print(f"  生成图表: {summary['charts_created']}", "CYAN")
        printer.print(f"  策略报告: {summary['strategy_report']}", "CYAN")
    except Exception as e:
        printer.print("\n" + "=" * 80, "RED")
        printer.print(f"‼️ 执行失败! 错误: {repr(e)}", "RED")
        printer.print("=" * 80, "RED")
        import traceback
        printer.print(traceback.format_exc(), "RED")
    
    printer.print("\n" + "=" * 80, "WHITE")
    printer.print("✨ 程序执行结束 ✨", "GREEN")
    printer.print("=" * 80, "WHITE")
