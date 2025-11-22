import os
import io
import base64
import requests
from datetime import datetime
from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Image, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.lib import colors
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

class PDFGenerator:
    """PDF报告生成器"""
    
    def __init__(self, base_dir):
        self.base_dir = base_dir
        self.results_dir = os.path.join(base_dir, 'results')
        self.charts_dir = os.path.join(self.results_dir, 'charts')
        
        # 注册中文字体（如果可用）
        try:
            # 尝试注册常见的中文字体
            font_paths = [
                'C:\\Windows\\Fonts\\simsun.ttc',  # 宋体
                'C:\\Windows\\Fonts\\simhei.ttf',  # 黑体
                'C:\\Windows\\Fonts\\msyh.ttc',    # 微软雅黑
            ]
            
            for font_path in font_paths:
                if os.path.exists(font_path):
                    font_name = os.path.basename(font_path).split('.')[0]
                    pdfmetrics.registerFont(TTFont(font_name, font_path))
                    self.chinese_font = font_name
                    break
            else:
                self.chinese_font = 'Helvetica'
        except:
            self.chinese_font = 'Helvetica'
    
    def generate_pdf_report(self, start_date, end_date):
        """生成PDF报告"""
        
        # 创建PDF文件
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, topMargin=1*inch, 
                                bottomMargin=1*inch, leftMargin=0.75*inch, 
                                rightMargin=0.75*inch)
        
        # 获取样式
        styles = getSampleStyleSheet()
        
        # 创建自定义样式
        title_style = ParagraphStyle(
            'ChineseTitle',
            parent=styles['Heading1'],
            fontName=self.chinese_font,
            fontSize=18,
            spaceAfter=30,
            alignment=1  # 居中
        )
        
        heading_style = ParagraphStyle(
            'ChineseHeading',
            parent=styles['Heading2'],
            fontName=self.chinese_font,
            fontSize=14,
            spaceAfter=12,
            textColor=colors.HexColor('#2c3e50')
        )
        
        normal_style = ParagraphStyle(
            'ChineseNormal',
            parent=styles['Normal'],
            fontName=self.chinese_font,
            fontSize=10,
            spaceAfter=12
        )
        
        # 构建PDF内容
        story = []
        
        # 标题
        story.append(Paragraph("融资余额信号分析系统报告", title_style))
        story.append(Spacer(1, 0.2*inch))
        
        # 报告信息
        info_text = f"""
        分析日期范围: {start_date} 至 {end_date}<br/>
        生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}<br/>
        报告类型: 图表分析报告
        """
        story.append(Paragraph(info_text, normal_style))
        story.append(Spacer(1, 0.3*inch))
        
        # 图表部分
        chart_files = [
            ("融资余额趋势图", "融资余额趋势图.html"),
            ("市场成交额趋势图", "成交额趋势图.html"),
            ("市场总市值趋势图", "总市值趋势图.html"),
            ("融资余额/成交额比率图", "融资余额成交额比率图.html"),
            ("市场融资杠杆率图", "融资杠杆率图.html")
        ]
        
        for chart_name, chart_file in chart_files:
            chart_path = os.path.join(self.charts_dir, chart_file)
            
            if os.path.exists(chart_path):
                # 添加图表标题
                story.append(Paragraph(chart_name, heading_style))
                story.append(Spacer(1, 0.1*inch))
                
                # 添加图表占位符（实际实现需要将图表转换为图片）
                placeholder_text = f"图表: {chart_name}"
                story.append(Paragraph(placeholder_text, normal_style))
                story.append(Spacer(1, 0.2*inch))
                
                # 添加分隔线
                story.append(Spacer(1, 0.1*inch))
                story.append(self._create_separator())
                story.append(Spacer(1, 0.2*inch))
        
        # 生成PDF
        doc.build(story)
        
        # 获取PDF内容
        pdf_content = buffer.getvalue()
        buffer.close()
        
        return pdf_content
    
    def _create_separator(self):
        """创建分隔线"""
        from reportlab.platypus import Table
        
        data = [[""]]
        table = Table(data, colWidths=[5*inch])
        table.setStyle(TableStyle([
            ('LINEBELOW', (0, 0), (-1, -1), 1, colors.grey),
            ('LINEABOVE', (0, 0), (-1, -1), 1, colors.grey),
        ]))
        return table
    
    def _convert_chart_to_image(self, chart_path):
        """将图表HTML转换为图片（简化实现）"""
        # 在实际实现中，这里需要使用Selenium或其他工具来渲染图表并截图
        # 由于复杂性，这里返回一个占位符
        
        # 创建简单的占位符图片
        from reportlab.lib.utils import ImageReader
        
        # 创建一个简单的占位符
        placeholder_path = os.path.join(self.base_dir, 'placeholder.png')
        
        # 如果占位符图片不存在，创建一个
        if not os.path.exists(placeholder_path):
            self._create_placeholder_image(placeholder_path)
        
        return Image(placeholder_path, width=5*inch, height=3*inch)
    
    def _create_placeholder_image(self, path):
        """创建占位符图片"""
        from reportlab.lib.pagesizes import letter
        from reportlab.pdfgen import canvas
        
        c = canvas.Canvas(path, pagesize=(400, 200))
        c.setFillColor(colors.lightgrey)
        c.rect(0, 0, 400, 200, fill=1)
        c.setFillColor(colors.black)
        c.setFont("Helvetica", 12)
        c.drawString(150, 100, "图表占位符")
        c.save()

def create_pdf_report(base_dir, start_date, end_date):
    """创建PDF报告的便捷函数"""
    generator = PDFGenerator(base_dir)
    return generator.generate_pdf_report(start_date, end_date)