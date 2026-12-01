# Chuyến xe lúc nửa đêm · bản dựng thử có rig

Bản dựng dọc 720 × 1280, 30 fps, 35 giây. Phụ đề tiếng Việt. Không có track âm thanh.

## Chạy lại

Từ thư mục viral-factory:

```sh
.b6-venv/bin/python projects/chuyen-xe-b6/render_silent.py outputs/chuyen-xe-luc-nua-dem-render-moi.mp4
```

Công cụ xuất cần FFmpeg. Thư mục art chứa tranh gốc tạo cho kịch bản và các sprite cắt ra từ atlas. Trình dựng dùng bộ giải IK phẳng của B6 và trình vẽ phụ đề của B6 với Arial Bold trên macOS để đủ dấu tiếng Việt. Đầu, thân, tay chân, xe, bánh trước và khẩu trang được ghép theo từng lớp. Các đích của cổ tay được đặt theo vị trí xe, vai hoặc khẩu trang trong hệ tọa độ cảnh. Phối cảnh và lớp ánh sáng thay đổi độc lập với nhân vật.

## Phạm vi kiểm chứng

Mẫu Hong Kong V90 được chạy qua trình tái dựng chính thức của skill trong projects/b6-v90-baseline. Eiffel V44 bản dọc là chuẩn so sánh phần nhìn và diễn hoạt. Bản phim mới dùng trình xuất im lặng riêng. Trình production chính thức yêu cầu bản phối âm và bộ dữ liệu nhân vật theo từng góc nhìn. Bản dựng im lặng hiện dùng một góc nhân vật chính, các biến thể khuôn mặt cứng và chưa có bộ đánh giá toàn diện theo compositor production. Các lớp tranh tham chiếu của demo chỉ dùng để đối chiếu.

## Vòng đối chiếu chuyển động

Clip Eiffel V44 bản dọc dùng để đối chiếu bố cục, nhịp hình và nét tay chân. Trích đoạn Hong Kong V90 dùng để đối chiếu động tác cầm đồ, phản ứng và chiều sâu cảnh. Các clip theo cụm cảnh được phát cạnh mẫu ở 1×. Dùng `--range START END` để render riêng cụm bị lỗi.

| Cụm cảnh | Sửa sau khi xem thử | Điểm còn thấp hơn mẫu |
|---|---|---|
| 0–16 giây | Tách đường dẫn khỏi cổng nghĩa địa, thêm lớp lá gần camera, sửa vòng quay bánh dưới phuộc, dựng góc phản chiếu riêng. | Dùng góc xe ba phần tư và hai điểm nắm riêng cho câu hỏi của Hùng. Tỷ lệ xe và khối lượng khi chuyển góc vẫn cần đối chiếu thêm. |
| 16–24 giây | Tách giảm tốc, đưa tay, giữ trên vai, giật vai và chống chân. Rà hình ở 20,83, 20,93 và 21,10 giây. | Lúc tải trọng chuyển sang chân, chuyển động của thân và hông còn ít. |
| 24–35 giây | Dùng mặt vẽ chính diện, khẩu trang rời theo điểm nắm, chuyển khẩu trang sang tay còn lại rồi chỉ đường. Hạ đường chỉ xuống dưới mặt Hùng. | Biểu cảm mặt còn ít nhịp chuyển tiếp và góc dãy trọ vẫn dùng một tranh hậu cảnh phối với lớp tiền cảnh. |

Bản `ban-ra-soat-02` ghép đủ 35 giây và giữ tiếng Việt, không kèm track âm thanh. Đây là bản rà chuyển động. Chưa đạt mức chấp nhận tương đương demo và chưa có xác nhận QA pixel của compositor production trên toàn bộ các khớp và tương tác.
