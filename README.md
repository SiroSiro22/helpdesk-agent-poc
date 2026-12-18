# Helpdesk Agent (POC) — SiroTech

Lab Buổi 1: xây dựng Helpdesk Agent tối thiểu cho cửa hàng thiết bị công nghệ hư cấu **SiroTech** (bán bàn phím cơ, chuột, tai nghe, màn hình, SSD và phụ kiện máy tính).

## 5 loại yêu cầu khách hàng hay gửi

1. **Tra cứu đơn hàng (`order_lookup`)**: Khách hỏi trạng thái giao hàng, mã vận đơn hoặc kiểm tra đơn đã đặt theo mã đơn / số điện thoại.
   - Ví dụ: *"Kiểm tra giúp mình đơn DH-2026-001 đã giao chưa?"*
2. **Kiểm tra tồn kho và giá (`inventory_check`)**: Khách hỏi sản phẩm còn hàng không, giá bán và chi nhánh còn hàng.
   - Ví dụ: *"Bàn phím Keychron K2 Pro còn hàng không, giá bao nhiêu?"*
3. **Bảo hành và đổi trả (`warranty_return`)**: Khách báo sản phẩm lỗi kỹ thuật hoặc muốn đổi trả trong hạn.
   - Ví dụ: *"Chuột mới mua tuần trước bị double-click, bảo hành như thế nào?"*
4. **Huỷ đơn hoặc đổi thông tin giao hàng (`order_cancel_modify`)**: Khách muốn huỷ đơn mới đặt hoặc đổi địa chỉ / SĐT nhận hàng.
   - Ví dụ: *"Cho mình huỷ đơn DH-2026-003 được không?"*
5. **Hỗ trợ chung (`general_support`)**: Hỏi giờ mở cửa, phí vận chuyển, xuất hoá đơn VAT hoặc tư vấn cơ bản.
   - Ví dụ: *"Shop có xuất hoá đơn VAT không?"*

## Cách chạy

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Điền FITAI_API_KEY vào file .env

pytest
python run_samples.py
python main.py --trace
python main.py "Kiểm tra giúp mình đơn DH-2026-001" --trace
```
