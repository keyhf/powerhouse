# macroeconomics_dashboard/backtest_strategy.py
"""宏观经济数据回测策略模块"""

import pandas as pd
import numpy as np
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
from matplotlib.patches import Circle
import os
from datetime import datetime
from data_fetcher import MacroDataFetcher
from module_config import RED_ALERT_CONFIG, YELLOW_ALERT_CONFIG, PLOT_CONFIG, COMPOSITE_SCORE_WEIGHTS, color_print

# 设置中文字体支持
try:
    plt.rcParams['font.sans-serif'] = ['SimHei', 'WenQuanYi Micro Hei', 'Heiti TC', 'Arial Unicode MS']  # 用来正常显示中文标签
    plt.rcParams['axes.unicode_minus'] = False  # 用来正常显示负号
    color_print("[PLOT] 已设置中文字体支持", "GREEN")
except Exception as e:
    color_print(f"[PLOT] 设置中文字体时出错: {str(e)}", "YELLOW")

class MacroBacktester:
    def __init__(self):
        self.fetcher = MacroDataFetcher()
        self.data = self.fetcher.merge_macro_data()
        self._preprocess_data()
        
    def display_data_table(self):
        """显示所有获取的宏观经济数据表格"""
        color_print("[DATA] 显示宏观经济数据表格", "BLUE")
        
        # 创建数据表格目录
        data_table_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data_tables")
        os.makedirs(data_table_dir, exist_ok=True)
        
        # 获取当前日期时间作为文件名的一部分
        current_time = datetime.now().strftime("%Y%m%d_%H%M%S")
        excel_filename = os.path.join(data_table_dir, f"macro_data_table_{current_time}.xlsx")
        csv_filename = os.path.join(data_table_dir, f"macro_data_table_{current_time}.csv")
        
        try:
            # 选择要显示的列
            columns_to_display = ['date', 'cpi_yoy', 'ppi_yoy', 'pmi', 'm1_yoy', 'm2_yoy', 
                                  'm1_m2_diff', 'cpi_ppi_diff', 'bond_yield_10y', 'shibor_3m']
            
            # 如果存在社融数据，也添加到显示列中
            if 'inc_month' in self.data.columns:
                columns_to_display.extend(['inc_month', 'inc_cumval', 'stk_endval'])
            
            # 添加预警信号列
            if 'red_alert' in self.data.columns:
                columns_to_display.extend(['red_alert', 'yellow_alert'])
            
            # 确保所有列都存在于数据中
            available_columns = [col for col in columns_to_display if col in self.data.columns]
            display_data = self.data[available_columns].copy()
            
            # 格式化日期列
            if 'date' in display_data.columns:
                display_data['date'] = display_data['date'].dt.strftime('%Y-%m-%d')
            
            # 保存为Excel文件（带格式）
            with pd.ExcelWriter(excel_filename, engine='xlsxwriter') as writer:
                display_data.to_excel(writer, index=False, sheet_name='宏观经济数据')
                
                # 获取工作表
                worksheet = writer.sheets['宏观经济数据']
                
                # 设置列宽和格式
                for col_num, col_name in enumerate(display_data.columns):
                    # 计算列宽（基础宽度 + 额外空间）
                    max_len = max(display_data[col_name].astype(str).map(len).max(), len(col_name)) + 2
                    worksheet.set_column(col_num, col_num, min(max_len, 20))  # 限制最大宽度
                
                # 添加标题格式
                header_format = writer.book.add_format({
                    'bold': True,
                    'text_wrap': True,
                    'valign': 'top',
                    'fg_color': '#D7E4BC',
                    'border': 1
                })
                
                # 应用标题格式
                for col_num, value in enumerate(display_data.columns.values):
                    worksheet.write(0, col_num, value, header_format)
                
                # 如果有预警信号列，设置条件格式
                for row_num in range(1, len(display_data) + 1):
                    # 红灯信号格式
                    if 'red_alert' in display_data.columns:
                        if display_data.iloc[row_num-1]['red_alert']:
                            worksheet.write(row_num, display_data.columns.get_loc('red_alert'), 'TRUE', 
                                           writer.book.add_format({'bg_color': '#FFC7CE', 'font_color': '#9C0006'}))
                    # 黄灯信号格式
                    if 'yellow_alert' in display_data.columns:
                        if display_data.iloc[row_num-1]['yellow_alert']:
                            worksheet.write(row_num, display_data.columns.get_loc('yellow_alert'), 'TRUE', 
                                           writer.book.add_format({'bg_color': '#FFEB9C', 'font_color': '#9C6500'}))
            
            # 保存为CSV文件（用于快速查看）
            display_data.to_csv(csv_filename, index=False, encoding='utf-8-sig')
            
            color_print(f"[DATA] 数据表格已保存到: {excel_filename}", "GREEN")
            color_print(f"[DATA] 数据CSV已保存到: {csv_filename}", "GREEN")
            
            # 显示最新的N行数据用于快速预览
            preview_rows = min(10, len(display_data))
            color_print(f"\n[DATA] 最新{preview_rows}行数据预览:", "CYAN")
            print(display_data.tail(preview_rows).to_string(index=False))
            
        except Exception as e:
            color_print(f"[DATA] 保存数据表格时出错: {str(e)}", "RED")
    
    def _preprocess_data(self):
        """数据预处理（标准化+信号生成）"""
        color_print("[PROCESS] 开始数据预处理", "BLUE")
        
        # 计算移动平均线
        self.data['cpi_ma12'] = self.data['cpi_yoy'].rolling(window=12).mean()
        self.data['ppi_ma12'] = self.data['ppi_yoy'].rolling(window=12).mean()
        
        # 生成预警信号
        # 红灯信号：PMI低于阈值且国债收益率环比下降
        self.data['red_alert'] = (self.data['pmi'] < RED_ALERT_CONFIG['PMI_THRESHOLD'])
        if RED_ALERT_CONFIG['BOND_YIELD_DECAY']:
            self.data['red_alert'] = self.data['red_alert'] & (self.data['bond_yield_10y'] < self.data['bond_yield_10y'].shift(1))
        
        # 确认期过滤
        if RED_ALERT_CONFIG['CONFIRM_PERIOD'] > 1:
            self.data['red_alert_rolling'] = self.data['red_alert'].rolling(window=RED_ALERT_CONFIG['CONFIRM_PERIOD']).sum()
            self.data['red_alert'] = (self.data['red_alert_rolling'] >= RED_ALERT_CONFIG['CONFIRM_PERIOD'])
        
        # 黄灯信号：CPI过高或PPI连续负增长
        self.data['yellow_alert'] = (self.data['cpi_yoy'] > YELLOW_ALERT_CONFIG['CPI_THRESHOLD'])
        
        # 计算PPI连续负增长月数
        if 'ppi_yoy' in self.data.columns:
            self.data['ppi_negative'] = (self.data['ppi_yoy'] < 0).astype(int)
            self.data['ppi_negative_streak'] = self.data['ppi_negative'].groupby((self.data['ppi_negative'] != self.data['ppi_negative'].shift()).cumsum()).cumsum()
            self.data['yellow_alert'] = self.data['yellow_alert'] | (self.data['ppi_negative_streak'] >= YELLOW_ALERT_CONFIG['PPI_NEGATIVE_MONTHS'])
        
        # Z-score标准化
        for col in ['cpi_yoy', 'ppi_yoy', 'pmi', 'bond_yield_10y', 'shibor_3m']:
            if col in self.data.columns:
                mean = self.data[col].mean()
                std = self.data[col].std()
                if std > 0:  # 避免除以零
                    self.data[f'{col}_z'] = (self.data[col] - mean) / std
        
        # 计算社融存量环比变化比例
        if 'stk_endval' in self.data.columns:
            self.data['stk_mom'] = self.data['stk_endval'].pct_change(1) * 100  # 环比增长率(%)
            self.data['stk_mom'] = self.data['stk_mom'].fillna(method='bfill')
            
            # 计算环比变化比例的一阶导数（变化速率）
            self.data['stk_mom_derivative'] = self.data['stk_mom'].diff()  # 一阶导数
            self.data['stk_mom_derivative'] = self.data['stk_mom_derivative'].fillna(method='bfill')
            
            # 计算社融存量同比增长率
            self.data['stk_yoy'] = self.data['stk_endval'].pct_change(12) * 100  # 同比增长率(%)
            self.data['stk_yoy'] = self.data['stk_yoy'].fillna(method='bfill')
        
        color_print("[PROCESS] 数据预处理完成", "GREEN")
    
    def plot_dashboard(self):
        """生成宏观经济仪表盘可视化"""
        color_print("[PLOT] 开始生成宏观经济仪表盘", "BLUE")
        
        # 创建图表
        fig, axs = plt.subplots(3, 1, figsize=PLOT_CONFIG['FIGURE_SIZE'])  # 修改为3行1列布局
        df = self.data.dropna().tail(PLOT_CONFIG['RECENT_MONTHS'])  # 最近N个月数据

        if df.empty:
            color_print("[PLOT] 没有足够的数据生成图表，使用模拟数据", "RED")
            # 创建模拟数据
            dates = pd.date_range(end=pd.Timestamp.now(), periods=PLOT_CONFIG['RECENT_MONTHS'], freq='ME')
            df = pd.DataFrame({
                'date': dates,
                'cpi_yoy': np.random.normal(2.0, 0.5, PLOT_CONFIG['RECENT_MONTHS']),
                'ppi_yoy': np.random.normal(1.0, 0.8, PLOT_CONFIG['RECENT_MONTHS']),
                'pmi': np.random.normal(51.0, 1.5, PLOT_CONFIG['RECENT_MONTHS']),
                'm1_m2_diff': np.random.normal(-3.0, 1.0, PLOT_CONFIG['RECENT_MONTHS']),
                'm1_yoy': 5.0 + np.random.normal(0, 0.5, PLOT_CONFIG['RECENT_MONTHS']),
                'm2_yoy': 8.0 + np.random.normal(0, 0.5, PLOT_CONFIG['RECENT_MONTHS']),
                'bond_yield_10y': np.random.normal(3.0, 0.2, PLOT_CONFIG['RECENT_MONTHS']),
                'shibor_3m': np.random.normal(2.5, 0.3, PLOT_CONFIG['RECENT_MONTHS']),
                'stk_endval': np.random.normal(250000, 50000, PLOT_CONFIG['RECENT_MONTHS']),  # 模拟社融存量
                'red_alert': [False]*PLOT_CONFIG['RECENT_MONTHS'],
                'yellow_alert': [False]*PLOT_CONFIG['RECENT_MONTHS']
            })
            # 随机设置一些信号
            df.loc[np.random.choice(df.index, size=3, replace=False), 'red_alert'] = True
            df.loc[np.random.choice(df.index, size=5, replace=False), 'yellow_alert'] = True
            df['cpi_ma12'] = df['cpi_yoy'].rolling(window=min(12, len(df))).mean()
            df['ppi_ma12'] = df['ppi_yoy'].rolling(window=min(12, len(df))).mean()
            df['cpi_ppi_diff'] = df['cpi_yoy'] - df['ppi_yoy']
            # 计算社融存量环比变化比例
            df['stk_mom'] = df['stk_endval'].pct_change(1) * 100  # 环比增长率(%)
            # 填充计算结果中的NaN值
            df['stk_mom'] = df['stk_mom'].fillna(method='bfill')
            
            # 计算环比变化比例的一阶导数（变化速率）
            df['stk_mom_derivative'] = df['stk_mom'].diff()  # 一阶导数
            
            # 计算社融存量同比增长率
            df['stk_yoy'] = df['stk_endval'].pct_change(12) * 100  # 同比增长率(%)
            df['stk_yoy'] = df['stk_yoy'].fillna(method='bfill')
            df['stk_mom_derivative'] = df['stk_mom_derivative'].fillna(method='bfill')

        # 窗口1: CPI、PPI、PMI对比分析
        ax1 = axs[0]
        ax1.set_title('宏观经济核心指标对比', fontsize=14)

        # CPI和PPI曲线 (左侧Y轴)
        ax1.plot(df['date'], df['cpi_yoy'], 'r-', linewidth=2, label='CPI同比')
        ax1.plot(df['date'], df['ppi_yoy'], 'b-', linewidth=2, label='PPI同比')
        ax1.set_ylabel('同比增长率(%)', fontsize=12)
        ax1.tick_params(axis='y')
        ax1.grid(True, alpha=0.3)

        # PMI曲线 (右侧Y轴)
        ax1_secondary = ax1.twinx()
        ax1_secondary.plot(df['date'], df['pmi'], 'g-', linewidth=2, label='PMI')
        ax1_secondary.axhline(y=50, color='gray', linestyle='--', alpha=0.7, label='PMI荣枯线')
        ax1_secondary.set_ylim(40, 60)
        ax1_secondary.set_ylabel('PMI', fontsize=12)
        ax1_secondary.tick_params(axis='y')

        # 合并图例
        lines1, labels1 = ax1.get_legend_handles_labels()
        lines2, labels2 = ax1_secondary.get_legend_handles_labels()
        ax1.legend(lines1 + lines2, labels1 + labels2, loc='upper left', fontsize=10)

        # 窗口2: M1-M2剪刀差时序分析
        ax2 = axs[1]
        ax2.set_title('M1-M2剪刀差时序变化', fontsize=14)

        if 'm1_m2_diff' in df.columns:
            # 绘制剪刀差曲线
            ax2.plot(df['date'], df['m1_m2_diff'], 'k-', linewidth=2, label='M1-M2剪刀差')

            # 添加零线参考
            ax2.axhline(y=0, color='gray', linestyle='--', alpha=0.7, label='零线')

            # 填充正负区域
            ax2.fill_between(df['date'], df['m1_m2_diff'], 0, 
                            where=(df['m1_m2_diff'] > 0), 
                            color='lightgreen', alpha=0.5, label='M1>M2区域')
            ax2.fill_between(df['date'], df['m1_m2_diff'], 0, 
                            where=(df['m1_m2_diff'] <= 0), 
                            color='lightcoral', alpha=0.5, label='M1<M2区域')

            ax2.set_ylabel('差值(%)', fontsize=12)
            ax2.grid(True, alpha=0.3)
            ax2.legend(loc='upper left', fontsize=10)

        # 窗口3: 社融与M2同比增长率对比分析
        ax3 = axs[2]
        ax3.set_title('社融与M2同比增长率对比', fontsize=14)

        # 调试打印
        print(f"[DEBUG] m2_yoy字段是否存在: {'m2_yoy' in df.columns}")
        print(f"[DEBUG] stk_yoy字段是否存在: {'stk_yoy' in df.columns}")
        if 'm2_yoy' in df.columns and 'stk_yoy' in df.columns:
            print(f"[DEBUG] m2_yoy字段的前5个值: {df['m2_yoy'].head().values}")
            print(f"[DEBUG] stk_yoy字段的前5个值: {df['stk_yoy'].head().values}")

        if 'm2_yoy' in df.columns and 'stk_yoy' in df.columns:
            # M2同比增长率曲线
            ax3.plot(df['date'], df['m2_yoy'], 'b-', linewidth=2, label='M2同比(%)')
            # 社融存量同比增长率曲线
            ax3.plot(df['date'], df['stk_yoy'], 'k-', linewidth=2, label='社融存量同比(%)')
            ax3.set_ylabel('同比增长率(%)', fontsize=12)
            ax3.grid(True, alpha=0.3)
            ax3.legend(loc='upper left', fontsize=10)

        # 窗口4: 预警面板、关键指标（作为独立图表）
        fig2, ax5 = plt.subplots(1, 1, figsize=(12, 4))
        ax5.axis('off')  # 关闭坐标轴

        # 创建预警仪表盘
        last_row = df.iloc[-1]

        # 信号灯系统
        circle_red = Circle((0.3, 0.5), radius=0.15, color='lightcoral' if 'red_alert' in last_row and last_row['red_alert'] else 'white', ec='black')
        circle_yellow = Circle((0.5, 0.5), radius=0.15, color='goldenrod' if 'yellow_alert' in last_row and last_row['yellow_alert'] else 'white', ec='black')
        circle_green = Circle((0.7, 0.5), radius=0.15, color='lightgreen' if not ('red_alert' in last_row and last_row['red_alert']) and not ('yellow_alert' in last_row and last_row['yellow_alert']) else 'white', ec='black')

        ax5.figure.gca().add_artist(circle_red)
        ax5.figure.gca().add_artist(circle_yellow)
        ax5.figure.gca().add_artist(circle_green)

        # 添加信号标识
        ax5.text(0.3, 0.5, '红灯' if 'red_alert' in last_row and last_row['red_alert'] else '正常', 
                ha='center', va='center', fontsize=12)
        ax5.text(0.5, 0.5, '黄灯' if 'yellow_alert' in last_row and last_row['yellow_alert'] else '正常', 
                ha='center', va='center', fontsize=12)
        ax5.text(0.7, 0.5, 
                f"综合景气: {self.calculate_composite_score(last_row)}", 
                ha='center', va='center', fontsize=12)

        # 添加关键指标数值
        metrics_y = 0.3
        if 'cpi_yoy' in last_row:
            ax5.text(0.1, metrics_y, f"CPI: {last_row['cpi_yoy']:.2f}%", fontsize=11)
        if 'ppi_yoy' in last_row:
            ax5.text(0.3, metrics_y, f"PPI: {last_row['ppi_yoy']:.2f}%", fontsize=11)
        if 'pmi' in last_row:
            ax5.text(0.5, metrics_y, f"PMI: {last_row['pmi']:.1f}", fontsize=11)
        if 'm1_m2_diff' in last_row:
            ax5.text(0.7, metrics_y, f"M1-M2: {last_row['m1_m2_diff']:.2f}%", fontsize=11)
        if 'bond_yield_10y' in last_row:
            ax5.text(0.9, metrics_y, f"10Y国债: {last_row['bond_yield_10y']:.2f}%", fontsize=11)

        # 日期和标题
        fig.suptitle(f'{PLOT_CONFIG["DASHBOARD_TITLE"]} (截至 {df.iloc[-1]["date"].strftime("%Y-%m")})', fontsize=18)
        plt.tight_layout(rect=[0, 0.03, 1, 0.95])

        # 保存主图表
        plt.savefig('macro_dashboard.png', dpi=PLOT_CONFIG['DPI'])
        plt.close()
        
        # 保存预警面板图表
        fig2.suptitle('宏观经济预警面板', fontsize=16)
        plt.tight_layout()
        plt.savefig('macro_alert_panel.png', dpi=PLOT_CONFIG['DPI'])
        plt.close()

        color_print("[PLOT] 宏观经济仪表盘已保存为 macro_dashboard.png", "GREEN")
    
    def calculate_composite_score(self, data_point):
        """计算经济综合景气分"""
        # 使用配置的权重计算综合景气分
        score = 0
        total_weight = 0
        
        # PMI占比
        if 'pmi' in data_point and COMPOSITE_SCORE_WEIGHTS.get('pmi', 0) > 0:
            # 标准化PMI得分 (40-60 -> 0-100)
            pmi_score = max(0, min(100, (data_point['pmi'] - 40) / 20 * 100))
            score += pmi_score * COMPOSITE_SCORE_WEIGHTS['pmi']
            total_weight += COMPOSITE_SCORE_WEIGHTS['pmi']
        
        # M1-M2剪刀差占比
        if 'm1_m2_diff' in data_point and COMPOSITE_SCORE_WEIGHTS.get('m1_m2_diff', 0) > 0:
            # 标准化M1-M2得分 (-6 to 2 -> 0-100)
            m1m2_score = max(0, min(100, (data_point['m1_m2_diff'] + 6) / 8 * 100))
            score += m1m2_score * COMPOSITE_SCORE_WEIGHTS['m1_m2_diff']
            total_weight += COMPOSITE_SCORE_WEIGHTS['m1_m2_diff']
        
        # CPI-PPI剪刀差占比
        if 'cpi_ppi_diff' in data_point and COMPOSITE_SCORE_WEIGHTS.get('cpi_ppi_diff', 0) > 0:
            # 标准化CPI-PPI得分 (-5 to 5 -> 0-100)
            cpi_ppi_score = max(0, min(100, (data_point['cpi_ppi_diff'] + 5) / 10 * 100))
            score += cpi_ppi_score * COMPOSITE_SCORE_WEIGHTS['cpi_ppi_diff']
            total_weight += COMPOSITE_SCORE_WEIGHTS['cpi_ppi_diff']
        
        # 确保总分合理
        if total_weight > 0:
            final_score = int(score / total_weight)
            return min(100, max(0, final_score))
        else:
            return 50  # 默认中间值
    
    def backtest_alert_accuracy(self):
        """回测预警信号准确度 - 红灯信号有效性检验"""
        color_print("[BACKTEST] 开始回测预警信号准确度", "BLUE")
        
        # 仅使用有效数据
        df = self.data.copy()
        df = df.dropna(subset=['date', 'pmi'])
        
        # 如果原始数据中没有足够的红灯信号，确保创建模拟数据进行演示
        use_simulation = False
        if df.empty or sum(df.get('red_alert', [False])) < 3:
            color_print("[BACKTEST] 数据不足或没有足够的信号，使用模拟数据进行回测演示", "YELLOW")
            use_simulation = True
            # 创建模拟数据进行演示
            dates = pd.date_range(end=pd.Timestamp.now(), periods=60, freq='ME')
            df = pd.DataFrame({
                'date': dates,
                'pmi': np.random.normal(51.0, 2.0, 60),
                'red_alert': [False]*60
            })
            # 随机设置一些红灯信号，确保有成功和失败的案例
            signal_indices = np.random.choice(range(12, 48), size=8, replace=False)
            df.loc[signal_indices, 'red_alert'] = True
            # 让约70%的信号成为有效的衰退信号
            for i, idx in enumerate(signal_indices):
                if i % 3 != 0:  # 2/3的信号为有效
                    # 有效信号：在信号后6个月PMI均值<48
                    df.loc[idx+1:idx+7, 'pmi'] = np.random.normal(46.0, 1.0, 7)
        
        # 检查红灯信号后6个月内的经济变化
        red_signals = df[df['red_alert']].index
        accuracy_count = 0
        valid_signals = []
        
        for idx in red_signals:
            if idx > len(df) - 7:  # 确保有6个月的数据进行验证
                continue  # 跳过无法验证的信号
                
            # 是否发生经济衰退（PMI持续<48）
            next_months = df.iloc[idx+1:idx+7]
            if not next_months.empty:
                is_valid = next_months['pmi'].mean() < 48
                
                if is_valid:
                    accuracy_count += 1
                
                valid_signals.append((df.loc[idx, 'date'], is_valid))
        
        # 保存回测结果
        total_signals = len(red_signals)
        valid_count = len(valid_signals)
        accuracy_rate = accuracy_count / valid_count if valid_count > 0 else 0
        
        result = {
            'total_signals': total_signals,
            'valid_signals': valid_count,
            'accuracy_rate': accuracy_rate,
            'signal_dates': valid_signals,
            'used_simulation': use_simulation
        }
        
        # 打印回测报告
        color_print(f"[BACKTEST] 回测报告:", "GREEN")
        color_print(f"  数据来源: {'模拟数据' if use_simulation else '实际数据'}", "GREEN")
        color_print(f"  总信号数: {total_signals}", "GREEN")
        color_print(f"  有效验证信号数: {valid_count}", "GREEN")
        color_print(f"  信号准确率: {accuracy_rate:.2%}", "GREEN")
        
        if valid_signals:
            color_print(f"  信号详情:", "GREEN")
            for date, is_valid in valid_signals:
                color_print(f"    {date.strftime('%Y-%m')}: {'有效' if is_valid else '无效'}", 
                           "GREEN" if is_valid else "RED")
        
        return result

if __name__ == "__main__":
    try:
        color_print("===== 宏观经济观测框架开始运行 ====", "BLUE")
        bt = MacroBacktester()
        # 在生成仪表盘前显示数据表格
        bt.display_data_table()
        bt.plot_dashboard()
        results = bt.backtest_alert_accuracy()
        color_print(f"信号准确率: {results['accuracy_rate']:.2%}", "GREEN")
        color_print("===== 宏观经济观测框架运行完成 ====", "GREEN")
    except Exception as e:
        color_print(f"程序运行出错: {str(e)}", "RED")
        import traceback
        traceback.print_exc()
        # 即使出错，也尝试生成基本的仪表盘
        try:
            color_print("尝试生成基础仪表盘...", "YELLOW")
            bt = MacroBacktester()
            # 在生成仪表盘前显示数据表格
            bt.display_data_table()
            bt.plot_dashboard()
            color_print("基础仪表盘生成成功", "GREEN")
        except:
            color_print("无法生成仪表盘", "RED")