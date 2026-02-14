from flask import Flask, request, jsonify, render_template_string, redirect
import sqlite3
import qrcode
import io
import base64
from datetime import datetime
import secrets
import os

app = Flask(__name__)

DATABASE = os.environ.get('DATABASE_PATH', '/data/qrcodes.db')

def get_db():
    conn = sqlite3.connect(DATABASE)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    os.makedirs(os.path.dirname(DATABASE), exist_ok=True)
    conn = get_db()
    conn.execute('''
        CREATE TABLE IF NOT EXISTS qr_codes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE NOT NULL,
            type TEXT NOT NULL,
            content TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    conn.commit()
    conn.close()

def generate_qr_code(data, code_id):
    from PIL import Image, ImageDraw, ImageFont
    
    # Generate QR code
    qr = qrcode.QRCode(version=1, box_size=10, border=5)
    qr.add_data(data)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="black", back_color="white")
    
    # Convert to PIL Image
    qr_img = qr_img.convert('RGB')
    
    # Add text at top
    qr_width, qr_height = qr_img.size
    text_height = 120
    new_height = qr_height + text_height
    
    # Create new image with space for text
    final_img = Image.new('RGB', (qr_width, new_height), 'white')
    
    # Draw ID text at top
    draw = ImageDraw.Draw(final_img)
    font = ImageFont.load_default(size=34)
    
    # Center the text
    bbox = draw.textbbox((0, 0), code_id, font=font)
    text_width = bbox[2] - bbox[0]
    text_x = (qr_width - text_width) // 2
    text_y = 20
    
    draw.text((text_x, text_y), code_id, fill='black', font=font)
    
    # Paste QR code below text
    final_img.paste(qr_img, (0, text_height))
    
    # Convert to base64
    buffered = io.BytesIO()
    final_img.save(buffered, format="PNG")
    img_str = base64.b64encode(buffered.getvalue()).decode()
    return img_str

# Main redirect/display endpoint
@app.route('/r/<code>')
def resolve_code(code):
    conn = get_db()
    row = conn.execute('SELECT * FROM qr_codes WHERE code = ?', (code,)).fetchone()
    conn.close()
    
    if not row:
        return "QR code not found", 404
    
    if row['type'] == 'redirect':
        return redirect(row['content'])
    else:  # text
        return render_template_string('''
            <!DOCTYPE html>
            <html>
            <head>
                <title>QR Code Content</title>
                <meta name="viewport" content="width=device-width, initial-scale=1">
                <style>
                    body { font-family: Arial, sans-serif; max-width: 800px; margin: 50px auto; padding: 20px; }
                    .content { background: #f5f5f5; padding: 20px; border-radius: 8px; white-space: pre-wrap; }
                </style>
            </head>
            <body>
                <h1>QR Code Content</h1>
                <div class="content">{{ content }}</div>
            </body>
            </html>
        ''', content=row['content'])

# API: Create new QR code
@app.route('/api/qr', methods=['POST'])
def create_qr():
    data = request.json
    qr_type = data.get('type', 'redirect')  # redirect or text
    content = data.get('content')
    custom_code = data.get('code')  # Optional custom code
    
    if not content:
        return jsonify({'error': 'Content is required'}), 400
    
    if qr_type not in ['redirect', 'text']:
        return jsonify({'error': 'Type must be redirect or text'}), 400
    
    # Generate unique code
    code = custom_code if custom_code else secrets.token_urlsafe(8)
    
    try:
        conn = get_db()
        conn.execute(
            'INSERT INTO qr_codes (code, type, content) VALUES (?, ?, ?)',
            (code, qr_type, content)
        )
        conn.commit()
        conn.close()
        
        # Generate QR code image
        base_url = request.host_url.rstrip('/')
        qr_url = f"{base_url}/r/{code}"
        qr_image = generate_qr_code(qr_url, code)
        
        return jsonify({
            'code': code,
            'url': qr_url,
            'qr_image': f"data:image/png;base64,{qr_image}",
            'type': qr_type,
            'content': content
        }), 201
    except sqlite3.IntegrityError:
        return jsonify({'error': 'Code already exists'}), 409

# API: Update QR code content
@app.route('/api/qr/<code>', methods=['PUT'])
def update_qr(code):
    data = request.json
    content = data.get('content')
    qr_type = data.get('type')
    
    if not content:
        return jsonify({'error': 'Content is required'}), 400
    
    conn = get_db()
    
    # Check if exists
    row = conn.execute('SELECT * FROM qr_codes WHERE code = ?', (code,)).fetchone()
    if not row:
        conn.close()
        return jsonify({'error': 'QR code not found'}), 404
    
    # Update
    if qr_type:
        conn.execute(
            'UPDATE qr_codes SET content = ?, type = ?, updated_at = ? WHERE code = ?',
            (content, qr_type, datetime.now(), code)
        )
    else:
        conn.execute(
            'UPDATE qr_codes SET content = ?, updated_at = ? WHERE code = ?',
            (content, datetime.now(), code)
        )
    
    conn.commit()
    conn.close()
    
    return jsonify({'code': code, 'content': content, 'message': 'Updated successfully'})

# API: Get QR code details
@app.route('/api/qr/<code>', methods=['GET'])
def get_qr(code):
    conn = get_db()
    row = conn.execute('SELECT * FROM qr_codes WHERE code = ?', (code,)).fetchone()
    conn.close()
    
    if not row:
        return jsonify({'error': 'QR code not found'}), 404
    
    return jsonify({
        'code': row['code'],
        'type': row['type'],
        'content': row['content'],
        'created_at': row['created_at'],
        'updated_at': row['updated_at']
    })

# API: List all QR codes
@app.route('/api/qr', methods=['GET'])
def list_qr():
    conn = get_db()
    rows = conn.execute('SELECT * FROM qr_codes ORDER BY created_at DESC').fetchall()
    conn.close()
    
    return jsonify([{
        'code': row['code'],
        'type': row['type'],
        'content': row['content'][:100] + ('...' if len(row['content']) > 100 else ''),
        'created_at': row['created_at'],
        'updated_at': row['updated_at']
    } for row in rows])

# API: Delete QR code
@app.route('/api/qr/<code>', methods=['DELETE'])
def delete_qr(code):
    conn = get_db()
    result = conn.execute('DELETE FROM qr_codes WHERE code = ?', (code,))
    conn.commit()
    conn.close()
    
    if result.rowcount == 0:
        return jsonify({'error': 'QR code not found'}), 404
    
    return jsonify({'message': 'Deleted successfully'})

# Simple web UI
@app.route('/')
def index():
    return render_template_string('''
<!DOCTYPE html>
<html>
<head>
    <title>QR Code Manager</title>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <style>
        * { box-sizing: border-box; }
        body { font-family: Arial, sans-serif; max-width: 1200px; margin: 0 auto; padding: 20px; background: #f0f0f0; }
        h1 { color: #333; }
        .container { background: white; padding: 20px; border-radius: 8px; margin-bottom: 20px; box-shadow: 0 2px 4px rgba(0,0,0,0.1); }
        input, textarea, select, button { width: 100%; padding: 10px; margin: 5px 0; border: 1px solid #ddd; border-radius: 4px; font-size: 14px; }
        button { background: #007bff; color: white; border: none; cursor: pointer; font-weight: bold; }
        button:hover { background: #0056b3; }
        .qr-list { display: grid; gap: 15px; }
        .qr-item { background: #f9f9f9; padding: 15px; border-radius: 6px; border-left: 4px solid #007bff; }
        .qr-item h3 { margin: 0 0 10px 0; color: #007bff; }
        .qr-item p { margin: 5px 0; color: #666; word-break: break-all; }
        .qr-item button { width: auto; margin-right: 10px; padding: 8px 15px; }
        .qr-item .delete { background: #dc3545; }
        .qr-item .delete:hover { background: #c82333; }
        .qr-preview { max-width: 200px; margin: 10px 0; }
        .success { color: #28a745; font-weight: bold; }
        .error { color: #dc3545; font-weight: bold; }
        label { font-weight: bold; display: block; margin-top: 10px; }
    </style>
</head>
<body>
    <h1>🔲 QR Code Manager</h1>
    
    <div class="container">
        <h2>Create New QR Code</h2>
        <form id="createForm">
            <label>Type:</label>
            <select id="type">
                <option value="redirect">Redirect (URL)</option>
                <option value="text">Display Text</option>
            </select>
            
            <label>Content:</label>
            <textarea id="content" rows="4" placeholder="Enter URL or text content..."></textarea>
            
            <label>Custom Code (optional):</label>
            <input type="text" id="customCode" placeholder="Leave blank for auto-generated">
            
            <button type="submit">Create QR Code</button>
        </form>
        <div id="createResult"></div>
    </div>
    
    <div class="container">
        <h2>Your QR Codes</h2>
        <input type="text" id="searchBox" placeholder="🔍 Search by code ID, content, or type..." oninput="filterQRCodes()">
        <div id="qrList" class="qr-list"></div>
    </div>
    
    <script>
        const API_BASE = '/api/qr';
        let allQRCodes = [];
        
        async function loadQRCodes() {
            const response = await fetch(API_BASE);
            allQRCodes = await response.json();
            displayQRCodes(allQRCodes);
        }
        
        function displayQRCodes(qrCodes) {
            const listDiv = document.getElementById('qrList');
            
            if (qrCodes.length === 0) {
                listDiv.innerHTML = '<p style="color: #999;">No QR codes found</p>';
                return;
            }
            
            listDiv.innerHTML = qrCodes.map(qr => `
                <div class="qr-item" id="qr-${qr.code}">
                    <h3>${qr.code}</h3>
                    <p><strong>Type:</strong> ${qr.type}</p>
                    <p><strong>Content:</strong> ${qr.content}</p>
                    <p><strong>URL:</strong> <a href="/r/${qr.code}" target="_blank">${window.location.origin}/r/${qr.code}</a></p>
                    <p><strong>Created:</strong> ${qr.created_at}</p>
                    <button onclick="editQR('${qr.code}')">Edit Content</button>
                    <button class="delete" onclick="deleteQR('${qr.code}')">Delete</button>
                </div>
            `).join('');
        }
        
        function filterQRCodes() {
            const searchTerm = document.getElementById('searchBox').value.toLowerCase();
            
            if (!searchTerm) {
                displayQRCodes(allQRCodes);
                return;
            }
            
            const filtered = allQRCodes.filter(qr => 
                qr.code.toLowerCase().includes(searchTerm) ||
                qr.type.toLowerCase().includes(searchTerm) ||
                qr.content.toLowerCase().includes(searchTerm)
            );
            
            displayQRCodes(filtered);
        }
        
        document.getElementById('createForm').addEventListener('submit', async (e) => {
            e.preventDefault();
            
            const type = document.getElementById('type').value;
            const content = document.getElementById('content').value;
            const customCode = document.getElementById('customCode').value;
            
            const response = await fetch(API_BASE, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ type, content, code: customCode || undefined })
            });
            
            const result = await response.json();
            const resultDiv = document.getElementById('createResult');
            
            if (response.ok) {
                resultDiv.innerHTML = `
                    <p class="success">✓ QR Code created successfully!</p>
                    <p><strong>Code:</strong> ${result.code}</p>
                    <p><strong>URL:</strong> <a href="${result.url}" target="_blank">${result.url}</a></p>
                    <img src="${result.qr_image}" class="qr-preview" alt="QR Code">
                `;
                document.getElementById('createForm').reset();
                loadQRCodes();
            } else {
                resultDiv.innerHTML = `<p class="error">Error: ${result.error}</p>`;
            }
        });
        
        async function editQR(code) {
            const newContent = prompt('Enter new content:');
            if (!newContent) return;
            
            const response = await fetch(`${API_BASE}/${code}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ content: newContent })
            });
            
            if (response.ok) {
                alert('Updated successfully!');
                loadQRCodes();
            } else {
                alert('Error updating QR code');
            }
        }
        
        async function deleteQR(code) {
            if (!confirm(`Delete QR code "${code}"?`)) return;
            
            const response = await fetch(`${API_BASE}/${code}`, {
                method: 'DELETE'
            });
            
            if (response.ok) {
                loadQRCodes();
            } else {
                alert('Error deleting QR code');
            }
        }
        
        loadQRCodes();
    </script>
</body>
</html>
    ''')

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5000, debug=False)