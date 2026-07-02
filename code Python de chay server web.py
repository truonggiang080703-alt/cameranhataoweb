import sqlite3
import time
import requests
from flask import Flask, request, jsonify, render_template_string
from datetime import datetime
from datetime import timedelta


# ================= CẤU HÌNH HỆ THỐNG =================

# Khởi tạo ứng dụng Flask
app = Flask(__name__)
# Tên file cơ sở dữ liệu SQLite (sẽ tự tạo nếu chưa có)
DB_NAME = "sensor.db" 

# Token truy cập API Pushbullet (Dùng để gửi thông báo về điện thoại)
# Lưu ý: Cần bảo mật token này trong thực tế
PUSHBULLET_TOKEN = "o.LXtyn401qJlmhZrLBemcQATSO9mq4ZhR"

ALERT_THRESHOLD = 150 # Ngưỡng cảnh báo (Nếu chỉ số VN_AQI vượt quá 150 thì sẽ tự động gửi thông báo về điện thoại)
ALERT_COOLDOWN = 120  # Thời gian "nghỉ" giữa 2 lần cảnh báo liên tiếp (giây)và Tránh việc spam thông báo liên tục khi chỉ số dao động quanh ngưỡng
last_alert_time = 0 # Biến lưu thời điểm gửi cảnh báo gần nhất

# ================= PHẦN GIAO DIỆN WEB (HTML/CSS/JS) =================
# Biến này chứa toàn bộ mã nguồn Frontend (HTML, CSS, JavaScript)
# Được nhúng trực tiếp vào Python để đơn giản hóa việc triển khai (Single File)
PAGE_HTML = """
<!DOCTYPE html>
<html lang="vi">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Hệ Thống Giám Sát Không Khí IoT</title>
    <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
    <style>
        /* CSS: Định dạng giao diện trang web */
        body { font-family: sans-serif; background: #91aac0; text-align: center; margin: 0; padding: 20px; }
        h1 { color: #333; }
        h2 { padding-bottom: 5px; margin-top: 50px; font-size: 20px; color: #dae0de; }

        /* Container chứa các thẻ hiển thị thông số */
        .dashboard { display: flex; flex-wrap: wrap; justify-content: center; gap: 15px; margin-bottom: 30px; }
        /* Định dạng từng thẻ (Card) thông số */
        .card { background: white; padding: 15px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); width: 180px; }
        .card h3 { margin: 0; font-size: 14px; color: #777; }
        .card .value { font-size: 28px; font-weight: bold; color: #333; margin: 10px 0; }
        .card .unit { font-size: 12px; color: #999; }
        
        /* Card AQI to bự */
        .card-aqi { width: 100%; max-width: 600px; color: white; transition: background 0.5s; }
        .card-aqi .value { color: white; font-size: 48px; }
        .card-aqi h3 { color: rgba(255,255,255,0.9); }
        /* Dòng này giúp chữ trạng thái (Vd: Xấu...) thành màu trắng đậm */
        .card-aqi .unit { color: #ffffff !important; font-weight: bold; font-size: 16px; margin-top: 5px; text-shadow: 1px 1px 2px rgba(0,0,0,0.2); }

        /* Màu sắc cảnh báo cho chỉ số AQI */
        .good { background: #00e400; }       /* Tốt */
        .moderate { background: #ffff00; }   /* TB */
        .unhealthy_for_sensitive_groups { background: #ff8000; }
        .unhealthy { background: #ff0000; }  /* Xấu */
        .very_unhealthy { background: #903f97 ;}
        .hazardous { background: #7e0024; }  /* Nguy hại */

        .chart-box { background: white; padding: 20px; border-radius: 12px; max-width: 800px; margin: auto; }

        .btn-history {
            background-color: #e74c3c;
            color: white;
            padding: 10px 20px;
            border: none;
            border-radius: 5px;
            font-size: 16px;
            cursor: pointer;
            margin-bottom: 20px;
            font-weight: bold;
        }
        .btn-history:hover { background-color: #c0392b; }


        .alert-container {
            display: flex;
            flex-direction: column;
            gap: 10px;
            max-height: 60vh;
            overflow-y: auto;
            padding: 5px;
        }

        .alert-card {
            background-color: #546e7a; /* Màu xám xanh */
            color: white;
            padding: 15px;
            border-radius: 8px;
            box-shadow: 0 2px 5px rgba(0,0,0,0.2);
            text-align: left;
            border-left: 6px solid #e74c3c; /* Viền đỏ bên trái để nhấn mạnh */
            font-family: sans-serif;
        }

        .alert-header {
            font-weight: bold;
            font-size: 16px;
            margin-bottom: 5px;
            display: flex;
            align-items: center;
            gap: 8px;
        }

        .alert-body {
            font-size: 14px;
            opacity: 0.9;
            line-height: 1.4;
        }

        .alert-time {
            font-size: 12px;
            color: #cfd8dc; /* Màu xám nhạt */
            margin-top: 8px;
            text-align: right;
            font-style: italic;
        }

        
        /* Khung nền mờ che màn hình */
        .modal {
            display: none; position: fixed; z-index: 1000; 
            left: 0; top: 0; width: 100%; height: 100%; 
            background-color: rgba(0,0,0,0.6); /* Đen mờ */
        }
        
        /* Hộp nội dung chính */
        .modal-content {
            background-color: #f1f2f6; /* Nền xám sáng */
            margin: 5% auto; padding: 20px;
            border-radius: 10px; width: 90%; max-width: 500px;
            max-height: 80vh; overflow-y: auto; /* Cho cuộn nếu dài */
        }
        
        .close-btn { float: right; font-size: 28px; cursor: pointer; color: #888; }
        .close-btn:hover { color: red; }

    
        .msg-card {
            background-color: #607d8b; /* Màu xám xanh */
            color: white;
            padding: 15px; margin-bottom: 10px;
            border-radius: 6px;
            border-left: 6px solid #ff5252; /* Viền đỏ cảnh báo */
            text-align: left;
            box-shadow: 0 2px 4px rgba(0,0,0,0.2);
            font-family: sans-serif;
        }
        .msg-title { font-weight: bold; font-size: 15px; margin-bottom: 5px; display: flex; align-items: center;}
        .msg-body { font-size: 13px; opacity: 0.9; line-height: 1.4; }
        .msg-time { font-size: 11px; text-align: right; margin-top: 8px; color: #cfd8dc; font-style: italic;}
    </style>
</head>
<body>
    <h1>HỆ THỐNG GIÁM SÁT CHẤT LƯỢNG KHÔNG KHÍ</h1>
    <h1>Tác giả: Ngô Hữu Trường Giang - MSSV: 20216414</h1>
    <h2>Các mức AQI theo màu: Tốt: Xanh - Trung Bình: Vàng - Kém: Cam - Xấu: Đỏ - Rầt xấu: Tím - Nguy hại: Nâu</h2>
    <button class="btn-history" onclick="openModal()">Xem Lịch sử Cảnh báo (Khi AQI > 150)</button>


    <div class="dashboard">
        <div id="aqi-card" class="card card-aqi good">
            <h3>Chỉ số AQI (VN_AQI)</h3>
            <div class="value" id="val-aqi">--</div>
            <div class="unit" id="status-text">Đang kết nối...</div>
        </div>
    </div>

    <div class="dashboard">
        <div class="card">
            <h3>Bụi PM2.5</h3>
            <div class="value" id="val-pm25">--</div>
            <div class="unit">µg/m³</div>
        </div>
        <div class="card">
            <h3>Bụi PM10</h3>
            <div class="value" id="val-pm10">--</div> 
            <div class="unit">µg/m³</div>
        </div>
        <div class="card">
            <h3>Nhiệt độ</h3>
            <div class="value" id="val-temp">--</div>
            <div class="unit">°C</div>
        </div>
        <div class="card">
            <h3>Độ ẩm</h3>
            <div class="value" id="val-hum">--</div>
            <div class="unit">%</div>
        </div>
        <div class="card">
            <h3>Khí CO</h3>
            <div class="value" id="val-co">--</div>
            <div class="unit">µg/m³</div>
        </div>
    </div>

    <div class="chart-box" style="margin-bottom: 20px;">
        <canvas id="chartAQI"></canvas>
    </div>
    <div class="chart-box" style="margin-bottom: 20px;">
        <canvas id="chartPM25"></canvas>
    </div>
    <div class="chart-box">
        <canvas id="chartPM10"></canvas>
    </div>

    <<div id="alertModal" class="modal">
        <div class="modal-content">
            <span class="close-btn" onclick="closeModal()">&times;</span>
            <h2 style="margin-top: 0; color: #333; text-align: center;">🔴 Cảnh báo gần đây</h2>
            
            <div id="msg-container">
                </div>
        </div>
    </div>
    
    <script>
        // Hàm tạo cấu hình nhanh cho biểu đồ
        function createChartConfig(label, color, bgColor) {
            return {
                type: 'line',
                data: {
                    labels: [],
                    datasets: [{
                        label: label,
                        data: [],
                        borderColor: color,
                        backgroundColor: bgColor,
                        fill: true,
                        tension: 0.3,
                        pointRadius: 3
                    }]
                },
                options: { 
                    animation: false,
                    responsive: true,
                    scales: { y: { beginAtZero: true } }
                }
            };
        }

        // 1. Biểu đồ AQI (Màu đỏ/cam)
        const ctxAQI = document.getElementById('chartAQI').getContext('2d');
        const chartAQI = new Chart(ctxAQI, createChartConfig('Chỉ số VN_AQI', '#e74c3c', 'rgba(231, 76, 60, 0.2)'));

        // 2. Biểu đồ PM2.5 (Màu xanh dương)
        const ctxPM25 = document.getElementById('chartPM25').getContext('2d');
        const chartPM25 = new Chart(ctxPM25, createChartConfig('Bụi PM2.5 (µg/m³)', '#3498db', 'rgba(52, 152, 219, 0.2)'));

        // 3. Biểu đồ PM10 (Màu tím hoặc xanh lá)
        const ctxPM10 = document.getElementById('chartPM10').getContext('2d');
        const chartPM10 = new Chart(ctxPM10, createChartConfig('Bụi PM10 (µg/m³)', '#9b59b6', 'rgba(155, 89, 182, 0.2)'));

        // Hàm cập nhật dữ liệu (AJAX)
        function updateData() {
            fetch('/api/get_json')
                .then(res => res.json())
                .then(data => {
                    if (!data.current) return;

                    // 1. Điền số hiển thị (Thêm dòng PM10)
                    document.getElementById('val-pm25').innerText = data.current.pm25;
                    document.getElementById('val-pm10').innerText = data.current.pm10; // Mới
                    document.getElementById('val-temp').innerText = data.current.temp;
                    document.getElementById('val-hum').innerText = data.current.hum;
                    document.getElementById('val-co').innerText = data.current.co;
                    document.getElementById('val-aqi').innerText = data.current.aqi;

                    // 2. Đổi màu thẻ AQI & Trạng thái
                    let aqi = data.current.aqi;
                    let card = document.getElementById('aqi-card');
                    let status = document.getElementById('status-text');
                    
                    card.className = 'card card-aqi'; 
                    if(aqi <= 50) { card.classList.add('good'); status.innerText = "Chất lượng Tốt"; }
                    else if(aqi <= 100) { card.classList.add('moderate'); status.innerText = "Trung Bình"; }
                    else if(aqi <= 150) { card.classList.add('unhealthy_for_sensitive_groups'); status.innerText = "Xấu - Không tốt cho người nhạy cảm"; }
                    else if(aqi <= 200) { card.classList.add('unhealthy'); status.innerText = "Xấu - Hạn chế ra ngoài trời"; }
                    else if(aqi <= 300) { card.classList.add('very_unhealthy'); status.innerText = "Rất Xấu - Nên ở trong nhà"; }
                    else { card.classList.add('hazardous'); status.innerText = "Nguy hại - NGUY HIỂM - Đóng cửa sổ"; }

                    // 3. Cập nhật dữ liệu cho 3 biểu đồ
                    // Chart AQI
                    chartAQI.data.labels = data.labels;
                    chartAQI.data.datasets[0].data = data.aqi_list;
                    chartAQI.update();

                    // Chart PM2.5
                    chartPM25.data.labels = data.labels;
                    chartPM25.data.datasets[0].data = data.pm25_list;
                    chartPM25.update();

                    // Chart PM10
                    chartPM10.data.labels = data.labels;
                    chartPM10.data.datasets[0].data = data.pm10_list; // Mới
                    chartPM10.update();
                })
                .catch(e => console.log(e));
        }


        function openModal() {
            document.getElementById('alertModal').style.display = "block";
            
            fetch('/api/get_alerts')
                .then(res => res.json())
                .then(data => {
                    let container = document.getElementById('msg-container');
                    container.innerHTML = ""; // Xóa nội dung cũ
                    
                    if (data.length === 0) {
                        container.innerHTML = "<p style='text-align:center; color:#777'>Không có cảnh báo nguy hiểm nào.</p>";
                        return;
                    }

                    // Vòng lặp tạo thẻ tin nhắn
                    data.forEach(item => {
                        let html = `
                            <div class="msg-card">
                                <div class="msg-title">🔴 CẢNH BÁO: AQI ${item.aqi}</div>
                                <div class="msg-body">
                                    Mức độ ô nhiễm cao.<br>
                                    PM2.5: <b>${item.pm25}</b> | PM10: <b>${item.pm10}</b>
                                </div>
                                <div class="msg-time">${item.time}</div>
                            </div>
                        `;
                        container.innerHTML += html;
                    });
                })
                .catch(e => console.log(e));
        }

        function closeModal() {
            document.getElementById('alertModal').style.display = "none";
        }
        
        // Bấm ra ngoài vùng trắng thì tự đóng
        window.onclick = function(event) {
            let modal = document.getElementById('alertModal');
            if (event.target == modal) {
                modal.style.display = "none";
            }
        }
        setInterval(updateData, 2000);
        updateData();
    </script>
</body>
</html>
"""

# ================= XỬ LÝ DATABASE & LOGIC =================

def init_db():
    """
    Hàm khởi tạo Cơ sở dữ liệu.
    Tạo bảng 'data' nếu chưa tồn tại.
    """
    with sqlite3.connect(DB_NAME) as conn:
        c = conn.cursor()
        c.execute('''CREATE TABLE IF NOT EXISTS data 
                     (id INTEGER PRIMARY KEY AUTOINCREMENT, 
                      pm25 REAL, pm10 REAL, co REAL, temp REAL, hum REAL, aqi INTEGER, 
                      timestamp TEXT)''')

def save_to_db(pm25, pm10, co, temp, hum, aqi):
    """
    Hàm để lưu dữ liệu đo được từ thiết bị xong đẩy lên server để đưa về máy tính lưu.
    """
    with sqlite3.connect(DB_NAME) as conn:
        c = conn.cursor()
        now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        c.execute("INSERT INTO data (pm25, pm10, co, temp, hum, aqi, timestamp) VALUES (?,?,?,?,?,?,?)",
                  (pm25, pm10, co, temp, hum, aqi, now))

def send_alert(aqi):
    """
    Hàm gửi cảnh báo qua Pushbullet API khi AQI vượt ngưỡng.
    Sử dụng cơ chế cooldown để tránh spam thông báo.
    """
    global last_alert_time
    if aqi > ALERT_THRESHOLD and (time.time() - last_alert_time > ALERT_COOLDOWN):
        try:
            title = f"🔴 CẢNH BÁO: AQI CAO ({aqi})"
            body = f"Chất lượng không khí đã đạt MỨC ĐỎ (AQI {aqi}). Có hại cho sức khỏe, hãy đóng cửa sổ ngay!"
            
            data_send = {
                "type": "note",
                "title": title,
                "body": body
            }
            
            resp = requests.post(
                'https://api.pushbullet.com/v2/pushes',
                json=data_send,
                headers={'Access-Token': PUSHBULLET_TOKEN}
            )
            
            if resp.status_code == 200:
                print(f">> Đã gửi cảnh báo Pushbullet: AQI {aqi}")
                last_alert_time = time.time()
            else:
                print("Lỗi gửi Pushbullet:", resp.text)
        except Exception as e:
            print(f"Lỗi kết nối Pushbullet: {e}")

# ================= CÁC ĐƯỜNG DẪN (ROUTES) =================

@app.route('/')
def home():
    """
    Route trang chủ (root): Trả về giao diện HTML dashboard.
    """
    return render_template_string(PAGE_HTML)

@app.route('/api/update', methods=['POST'])
def receive_data():
    """
    Route nhận dữ liệu từ thiết bị đo gửi không dây
    """
    try:
        
        pm25 = float(request.form.get('pm25', 0))
        pm10 = float(request.form.get('pm10', 0))
        co = float(request.form.get('co', 0))
        temp = float(request.form.get('temp', 0))
        hum = float(request.form.get('hum', 0))
        aqi = int(request.form.get('aqi', 0))

        dominant_pollutant = "PM2.5" if (pm25 > pm10) else "PM10" # Logic so sánh tương đối
        print(f"Nhận: PM2.5={pm25} | PM10={pm10} | VN_AQI={aqi} (Tác nhân chính có thể là {dominant_pollutant})")
        
        save_to_db(pm25, pm10, co, temp, hum, aqi)
        print(f"Nhận: PM2.5={pm25} | PM10={pm10} | AQI={aqi}")
        
        if aqi > ALERT_THRESHOLD:
            send_alert(aqi)
            
        return "OK", 200
    except:
        return "Error", 400

@app.route('/api/get_json')
def get_data_for_web():
    """
    API cung cấp dữ liệu JSON cho biểu đồ Web.
    Lấy 20 mẫu dữ liệu mới nhất.
    """
    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row #Để truy cập cột theo tên
        c = conn.cursor()
        c.execute("SELECT * FROM data ORDER BY id DESC LIMIT 20") #Lấy 20 dòng mới nhất (Giảm dần theo ID)
        rows = c.fetchall()

    # Đảo ngược lại danh sách để biểu đồ vẽ từ cũ -> mới (Trái -> Phải)
    rows = rows[::-1] 
    
    if not rows: return jsonify({})

    # Trả về JSON chứa các mảng dữ liệu
    return jsonify({
        'labels': [r['timestamp'].split(' ')[1] for r in rows],
        'pm25_list': [r['pm25'] for r in rows],
        'pm10_list': [r['pm10'] for r in rows], 
        'aqi_list': [r['aqi'] for r in rows],
        'current': { #Dữ liệu mới nhất
            'pm25': rows[-1]['pm25'],
            'pm10': rows[-1]['pm10'],
            'co': rows[-1]['co'],
            'temp': rows[-1]['temp'],
            'hum': rows[-1]['hum'],
            'aqi': rows[-1]['aqi']
        }
    })




@app.route('/api/get_alerts')
def get_alerts():
    """
    API lấy danh sách các lần cảnh báo (AQI > ngưỡng) trong 3 giờ qua.
    """
    three_hours_ago = (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")

    with sqlite3.connect(DB_NAME) as conn:
        conn.row_factory = sqlite3.Row
        c = conn.cursor()

        # Truy vấn các bản ghi có AQI vượt ngưỡng
        query = "SELECT * FROM data WHERE aqi > 150 AND timestamp >= ? ORDER BY id DESC"
        
        c.execute(query, (three_hours_ago,))
        rows = c.fetchall()
        
    if not rows: return jsonify([])

    # Trả về danh sách dạng JSON
    return jsonify([
        {
            'time': r['timestamp'].split(' ')[1],
            'aqi': r['aqi'],
            'pm25': r['pm25'],
            'pm10': r['pm10']        
        } for r in rows
    ])


# ================= CHẠY SERVER =================
if __name__ == '__main__':
    # 1. Khởi tạo Database
    init_db()
    # 2. Chạy Server Flask
    # host='0.0.0.0' để cho phép truy cập từ các thiết bị khác trong mạng LAN
    # port=5000 là cổng mặc định
    app.run(host='0.0.0.0', port=5000, debug=True, threaded=True, use_reloader=False)
