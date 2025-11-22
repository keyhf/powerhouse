from flask import Flask, render_template, request, redirect, url_for, send_from_directory, jsonify, send_file
import os
import subprocess
import sys
import shutil
import io
from datetime import datetime
from pdf_generator import create_pdf_report

app = Flask(__name__, template_folder='templates')

# 设置模板文件的默认编码为UTF-8
app.jinja_env.auto_reload = True
app.jinja_env.encoding = 'utf-8'

# 确保响应使用UTF-8编码
@app.after_request
def set_encoding(response):
    response.headers['Content-Type'] = 'text/html; charset=utf-8'
    return response

# 获取当前目录
base_dir = os.path.dirname(os.path.abspath(__file__))

@app.route('/')
def index():
    # 获取今天的日期并格式化为YYYY-MM-DD格式
    today = datetime.today().strftime('%Y-%m-%d')
    # 获取当前时间并格式化为YYYY-MM-DD HH:MM:SS格式
    now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    return render_template('index.html', today=today, now=now)

@app.route('/run_strategy', methods=['POST'])
def run_strategy():
    try:
        # 获取表单提交的日期
        start_date = request.form['startDate']
        end_date = request.form['endDate']
        
        # 将日期格式从YYYY-MM-DD转换为YYYYMMDD
        start_date_formatted = start_date.replace('-', '')
        end_date_formatted = end_date.replace('-', '')
        
        # 执行backtest_strategy.py脚本
        cmd = [sys.executable, os.path.join(base_dir, 'backtest_strategy.py'), 
               '--start_date', start_date_formatted, 
               '--end_date', end_date_formatted]
        
        # 捕获输出，明确指定使用UTF-8编码
        result = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', cwd=base_dir)
        
        if result.returncode == 0:
            # 执行成功，显示结果页面
            # 获取当前时间
            now = datetime.now()
            return render_template('result.html', 
                                  success=True, 
                                  start_date=start_date, 
                                  end_date=end_date, 
                                  output=result.stdout,
                                  now=now)
        else:
            # 执行失败，显示错误信息
            # 获取当前时间
            now = datetime.now()
            return render_template('result.html', 
                                  success=False, 
                                  start_date=start_date, 
                                  end_date=end_date, 
                                  error=result.stderr,
                                  now=now)
    except Exception as e:
        return render_template('result.html', 
                              success=False, 
                              start_date='', 
                              end_date='', 
                              error=str(e))

@app.route('/view_report')
def view_report():
    # 重定向到生成的报告页面
    results_dir = os.path.join(base_dir, 'results')
    report_path = os.path.join(results_dir, 'index.html')
    
    if os.path.exists(report_path):
        return send_from_directory(results_dir, 'index.html')
    else:
        return "报告文件不存在，请先生成分析报告。", 404

@app.route('/charts/<path:filename>')
def serve_charts(filename):
    # 提供charts目录下的文件
    charts_dir = os.path.join(base_dir, 'results', 'charts')
    chart_path = os.path.join(charts_dir, filename)
    
    if os.path.exists(chart_path):
        return send_from_directory(charts_dir, filename)
    else:
        return f"图表文件 {filename} 不存在。", 404

@app.route('/system_guide')
def system_guide():
    # 提供系统使用说明文件
    guide_file = os.path.join(base_dir, '系统使用说明简化版.html')
    
    # 如果简化版不存在，尝试使用原始版
    if not os.path.exists(guide_file):
        guide_file = os.path.join(base_dir, '系统使用说明.html')
    
    # 如果两个文件都不存在，返回404
    if not os.path.exists(guide_file):
        return "系统使用说明文件不存在。", 404
    
    # 发送文件
    return send_from_directory(base_dir, os.path.basename(guide_file))

@app.route('/clear_data', methods=['POST'])
def clear_data():
    """清除缓存数据和结果文件"""
    try:
        # 定义要清除的目录和文件
        cache_dir = os.path.join(base_dir, 'cache')
        results_dir = os.path.join(base_dir, 'results')
        
        # 清除缓存目录中的CSV文件
        if os.path.exists(cache_dir):
            for file in os.listdir(cache_dir):
                if file.endswith('.csv'):
                    file_path = os.path.join(cache_dir, file)
                    os.remove(file_path)
                    print(f"已删除缓存文件: {file_path}")
        
        # 清除结果目录中的文件
        if os.path.exists(results_dir):
            # 清除charts目录
            charts_dir = os.path.join(results_dir, 'charts')
            if os.path.exists(charts_dir):
                for file in os.listdir(charts_dir):
                    if file.endswith('.html'):
                        file_path = os.path.join(charts_dir, file)
                        os.remove(file_path)
                        print(f"已删除图表文件: {file_path}")
            
            # 清除结果目录中的其他文件
            for file in os.listdir(results_dir):
                file_path = os.path.join(results_dir, file)
                if os.path.isfile(file_path) and file.endswith(('.html', '.json', '.txt', '.csv')):
                    os.remove(file_path)
                    print(f"已删除结果文件: {file_path}")
        
        return jsonify({
            'success': True,
            'message': '数据清除完成！所有缓存数据和结果文件已删除。'
        })
    
    except Exception as e:
        return jsonify({
            'success': False,
            'message': f'清除数据时发生错误: {str(e)}'
        })

@app.route('/quick_guide')
def quick_guide():
    # 提供快速指南
    return render_template_string('''
    <!DOCTYPE html>
    <html lang="zh-CN">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>快速指南 - 融资余额信号分析系统</title>
        <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css" rel="stylesheet">
    </head>
    <body>
        <div class="container mt-5">
            <h1 class="text-center mb-4">融资余额信号分析系统 - 快速指南</h1>
            
            <div class="card mb-4">
                <div class="card-header bg-primary text-white">
                    <h3>系统功能</h3>
                </div>
                <div class="card-body">
                    <ul>
                        <li>从Tushare API获取融资余额、成交额、总市值等金融数据</li>
                        <li>处理和分析数据，生成关键指标</li>
                        <li>创建可视化图表，展示市场趋势</li>
                        <li>执行策略回测，提供投资参考</li>
                    </ul>
                </div>
            </div>
            
            <div class="card mb-4">
                <div class="card-header bg-success text-white">
                    <h3>使用步骤</h3>
                </div>
                <div class="card-body">
                    <ol>
                        <li>在首页选择开始日期和结束日期</li>
                        <li>点击"生成分析报告"按钮</li>
                        <li>等待系统获取数据并生成报告</li>
                        <li>点击"查看分析报告"按钮查看结果</li>
                    </ol>
                </div>
            </div>
            
            <div class="card mb-4">
                <div class="card-header bg-warning text-white">
                    <h3>注意事项</h3>
                </div>
                <div class="card-body">
                    <ul>
                        <li>数据获取可能需要一定时间，请耐心等待</li>
                        <li>确保您的计算机已连接互联网</li>
                        <li>生成的报告保存在results文件夹中</li>
                    </ul>
                </div>
            </div>
            
            <div class="text-center">
                <a href="/" class="btn btn-primary">返回首页</a>
            </div>
        </div>
        
        <script src="https://cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js"></script>
    </body>
    </html>
    ''')

@app.route('/download_pdf')
def download_pdf():
    """下载PDF报告"""
    try:
        # 从查询参数获取日期范围
        start_date = request.args.get('start_date', '')
        end_date = request.args.get('end_date', '')
        
        if not start_date or not end_date:
            return "缺少日期参数", 400
        
        # 生成PDF报告
        pdf_content = create_pdf_report(base_dir, start_date, end_date)
        
        # 创建文件名
        filename = f"融资余额分析报告_{start_date}_至_{end_date}.pdf"
        
        # 返回PDF文件
        return send_file(
            io.BytesIO(pdf_content),
            as_attachment=True,
            download_name=filename,
            mimetype='application/pdf'
        )
    
    except Exception as e:
        return f"生成PDF报告时发生错误: {str(e)}", 500

if __name__ == '__main__':
    print("正在启动融资余额信号分析系统...")
    print("请在浏览器中访问 http://localhost:5000")
    app.run(debug=True, host='0.0.0.0', port=5000)