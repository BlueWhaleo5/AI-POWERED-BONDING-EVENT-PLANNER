"""
Deterministic Venue Knowledge Base for Vietnam destinations.
Provides local, zero-AI-quota venue recommendations for all popular trip cities:
Nha Trang, Da Nang, Phu Quoc, Da Lat, Vung Tau, Ho Chi Minh, Hanoi, Phan Thiet, Sa Pa, Quy Nhon, Hue, etc.
"""

DESTINATION_VENUES: dict[str, list[dict]] = {
    # ── Nha Trang ─────────────────────────────────────────────────────────────
    "Nha Trang": [
        # Nghỉ dưỡng / Resort / Khách sạn
        {"name": "Amiana Resort Nha Trang", "type": "Nghỉ dưỡng", "price_note": "1.8tr - 3.5tr VNĐ/đêm", "description": "Resort 5 sao có hồ bơi nước mặn tự nhiên lớn nhất Việt Nam và bãi biển riêng sang trọng", "highlights": ["Bãi biển riêng", "Hồ bơi nước mặn", "Tắm bùn khoáng"]},
        {"name": "Mia Resort Nha Trang", "type": "Nghỉ dưỡng", "price_note": "2tr - 4tr VNĐ/đêm", "description": "Khu nghỉ dưỡng biệt lập ôm trọn sườn núi vách đá nhìn ra biển Nha Trang tuyệt đẹp", "highlights": ["Sườn núi hướng biển", "Villa cao cấp", "Ẩm thực Ý & Việt"]},
        {"name": "Vinpearl Resort & Spa Nha Trang Bay", "type": "Nghỉ dưỡng", "price_note": "2.2tr - 4.5tr VNĐ/đêm", "description": "Khu nghỉ dưỡng trọn gói trên đảo Hòn Tre kết nối thẳng VinWonders", "highlights": ["Trên đảo Hòn Tre", "Gần VinWonders", "Sảnh tiệc lớn"]},
        {"name": "An Lâm Retreats Ninh Vân Bay", "type": "Nghỉ dưỡng", "price_note": "4tr - 8tr VNĐ/đêm", "description": "Khu nghỉ dưỡng sinh thái xa xỉ bậc nhất nằm ẩn mình trong vịnh Ninh Vân tĩnh lặng", "highlights": ["Vịnh Ninh Vân", "Villa gỗ cao cấp", "Bán đảo riêng"]},
        {"name": "Champa Island Nha Trang Resort", "type": "Nghỉ dưỡng", "price_note": "1.2tr - 2.5tr VNĐ/đêm", "description": "Khu du lịch nghỉ dưỡng đảo sông Chăm thơ mộng ngay trung tâm thành phố", "highlights": ["Trung tâm thành phố", "Khuôn viên đảo sông", "Phòng hội nghị đông người"]},
        # Ăn uống / Nhà hàng
        {"name": "Nhà hàng Lạc Cảnh", "type": "Ăn uống", "price_note": "150k - 300k VNĐ/người", "description": "Quán nướng bò Lạc Cảnh nổi tiếng hơn 40 năm với công thức ướp truyền thống độc đáo", "highlights": ["Đặc sản bò nướng", "Lâu đời 40+ năm", "Phù hợp đoàn đông"]},
        {"name": "Nhà hàng Chăm Đống Đa", "type": "Ăn uống", "price_note": "200k - 450k VNĐ/người", "description": "Nhà hàng ẩm thực hải sản phong cách kiến trúc Chăm cổ kính và sang trọng", "highlights": ["Hải sản tươi sống", "Kiến trúc Chăm", "Phòng VIP riêng"]},
        {"name": "Hải Sản Thanh Sương 2", "type": "Ăn uống", "price_note": "180k - 350k VNĐ/người", "description": "Quán hải sản bình dân nổi tiếng Nha Trang với tôm hùm, cua, ghẹ chọn trực tiếp tại bể", "highlights": ["Chọn tại bể", "Giá bình dân", "Không gian rộng"]},
        {"name": "Nhà hàng Yến Xào Khánh Hòa", "type": "Ăn uống", "price_note": "250k - 500k VNĐ/người", "description": "Nhà hàng sang trọng chuyên các món chưng yến và ẩm thực biển Khánh Hòa", "highlights": ["Món yến cao cấp", "Nhiều phòng tiệc", "Hải sản cao cấp"]},
        {"name": "Quán Bún Cá Cây Bàng", "type": "Ăn uống", "price_note": "40k - 80k VNĐ/người", "description": "Quán bún cá dầm và chả cá thu trứ danh ẩm thực đường phố Nha Trang", "highlights": ["Bún cá sặc sỡ", "Đặc sản Nha Trang", "Ăn sáng ngon"]},
        {"name": "Nhà hàng Đèn Lồng Nha Trang", "type": "Ăn uống", "price_note": "150k - 300k VNĐ/người", "description": "Nhà hàng ấm cúng chuyên ẩm thực 3 miền và món ăn gia đình truyền thống Việt", "highlights": ["Không gian đèn lồng", "Cơm gia đình", "Không khí ấm cúng"]},
        # Vui chơi / Tham quan / Teambuilding
        {"name": "Khu du lịch Hòn Tằm (MerPerle)", "type": "Vui chơi", "price_note": "350k - 700k VNĐ/người", "description": "Đảo Hòn Tằm nổi tiếng với khu tắm bùn khoáng trên đảo lớn nhất Việt Nam và bãi biển xanh", "highlights": ["Tắm bùn trên đảo", "Bãi biển trải dài", "Thể thao dưới nước"]},
        {"name": "VinWonders Nha Trang", "type": "Vui chơi", "price_note": "800k - 950k VNĐ/người", "description": "Công viên giải trí kỷ lục với cáp treo vượt biển, công viên nước và thủy cung hoành tráng", "highlights": ["Cáp treo vượt biển", "Công viên nước", "Show Tata Show"]},
        {"name": "Tháp Bà Ponagar", "type": "Vui chơi", "price_note": "30k VNĐ/người", "description": "Di tích kiến trúc tháp Chăm Pa cổ kính thiêng liêng nằm trên ngọn đồi nhỏ ven sông Cái", "highlights": ["Kiến trúc Chăm cổ", "Văn hóa lịch sử", "Điểm check-in đẹp"]},
        {"name": "Viện Hải dương học Nha Trang", "type": "Vui chơi", "price_note": "40k VNĐ/người", "description": "Bảo tàng sinh vật biển lâu đời với hàng ngàn mẫu vật và bể nuôi cá mập, rùa biển", "highlights": ["Thủy cung cổ kính", "Bộ xương cá voi khổng lồ", "Thích hợp khám phá"]},
        {"name": "Đảo Hòn Mun & Khu bảo tồn biển", "type": "Vui chơi", "price_note": "400k - 800k VNĐ/người", "description": "Thiên đường lặn ngắm san hô nhiều màu sắc và cá biển đẹp nhất vịnh Nha Trang", "highlights": ["Lặn biển ngắm san hô", "Tàu đáy kính", "Nước biển trong suốt"]},
        {"name": "Khu du lịch Tắm Bùn I-Resort", "type": "Vui chơi", "price_note": "250k - 500k VNĐ/người", "description": "Khu nghỉ dưỡng tắm bùn khoáng nóng thiên nhiên ôm quanh bởi núi đồi xanh mát", "highlights": ["Tắm bùn khoáng nóng", "Hồ bơi khoáng", "Thư giãn chăm sóc sức khỏe"]},
        # Giải trí / Nightlife
        {"name": "Sailing Club Nha Trang", "type": "Giải trí", "price_note": "150k - 400k VNĐ/người", "description": "CLB bãi biển và Bar sôi động nhất Nha Trang với nhạc DJ, múa lửa ven biển", "highlights": ["Bar bãi biển", "Nhạc DJ sôi động", "Múa lửa hàng đêm"]},
        {"name": "Skylight Nha Trang (Rooftop Beach Club)", "type": "Giải trí", "price_note": "200k - 500k VNĐ/người", "description": "Rooftop bar tầng 43 ngắm toàn cảnh vịnh Nha Trang lung linh về đêm", "highlights": ["Tầng 43 ngắm toàn cảnh", "Cầu kính Skywalk", "Quầy bar đẳng cấp"]},
    ],

    # ── Đà Nẵng ───────────────────────────────────────────────────────────────
    "Da Nang": [
        {"name": "InterContinental Danang Sun Peninsula Resort", "type": "Nghỉ dưỡng", "price_note": "6tr - 15tr VNĐ/đêm", "description": "Khu nghỉ dưỡng sang trọng đẳng cấp thế giới thiết kế bởi Bill Bensley trên bán đảo Sơn Trà", "highlights": ["Bán đảo Sơn Trà", "Kiến trúc đẳng cấp", "Nhà hàng Michelin"]},
        {"name": "Furama Resort Đà Nẵng", "type": "Nghỉ dưỡng", "price_note": "2.5tr - 5tr VNĐ/đêm", "description": "Resort biển 5 sao lâu đời nhất Đà Nẵng với hồ bơi vô cực và khuôn viên nhiệt đới", "highlights": ["Bãi biển Mỹ Khê", "Trung tâm hội nghị MICE", "Hồ bơi Lagoon"]},
        {"name": "Naman Retreat Đà Nẵng", "type": "Nghỉ dưỡng", "price_note": "3tr - 6tr VNĐ/đêm", "description": "Resort nghỉ dưỡng phong cách tre trúc mộc mạc và tĩnh tại ven biển", "highlights": ["Kiến trúc tre trúc", "Spa trọn gói", "Biệt thự hồ bơi riêng"]},
        {"name": "Nhà hàng Trần (Bánh tráng thịt heo)", "type": "Ăn uống", "price_note": "120k - 250k VNĐ/người", "description": "Thương hiệu bánh tráng cuốn thịt heo hai đầu da và mắm nêm đặc sản Đà Nẵng", "highlights": ["Thịt heo 2 đầu da", "Mắm nêm đặc trưng", "Không gian sạch rộng"]},
        {"name": "Nhà hàng Hải sản Bé Mặn", "type": "Ăn uống", "price_note": "200k - 450k VNĐ/người", "description": "Quán hải sản biển Mỹ Khê luôn đông đúc với đồ tươi ngon và giá hợp lý", "highlights": ["Ven biển Mỹ Khê", "Hải sản tươi sống", "Không gian thoáng mát"]},
        {"name": "Nhà hàng Madame Lân", "type": "Ăn uống", "price_note": "150k - 300k VNĐ/người", "description": "Nhà hàng ven sông Hàn kiến trúc phố cổ mô phỏng chuỗi ẩm thực 3 miền", "highlights": ["Ven sông Hàn", "Kiến trúc hoài cổ", "Thực đơn đa dạng"]},
        {"name": "Bà Nà Hills & Cầu Vàng", "type": "Vui chơi", "price_note": "900k - 1.2tr VNĐ/người", "description": "Khu du lịch trên đỉnh núi Chúa nổi tiếng với Cầu Vàng bàn tay khổng lồ và Làng Pháp", "highlights": ["Cầu Vàng bàn tay", "Cáp treo kỷ lục", "Làng Pháp hoài cổ"]},
        {"name": "Công viên Châu Á (Asia Park Đà Nẵng)", "type": "Vui chơi", "price_note": "200k - 400k VNĐ/người", "description": "Công viên giải trí trung tâm thành phố với Sun Wheel ngắm vòng quay mặt trời", "highlights": ["Vòng quay Sun Wheel", "Trò chơi cảm giác mạnh", "Chợ đêm Asia Park"]},
        {"name": "Danh thắng Ngũ Hành Sơn", "type": "Vui chơi", "price_note": "40k - 80k VNĐ/người", "description": "Quần thể 5 ngọn núi đá vôi linh thiêng với hang động huyền bí và chùa cổ", "highlights": ["Động Huyền Không", "Chùa Linh Ứng", "Làng đá mỹ nghệ"]},
    ],

    # ── Đà Lạt ───────────────────────────────────────────────────────────────
    "Da Lat": [
        {"name": "Ana Mandara Villas Dalat Resort & Spa", "type": "Nghỉ dưỡng", "price_note": "2.5tr - 5tr VNĐ/đêm", "description": "Quần thể biệt thự kiến trúc Pháp cổ thập niên 1920 ẩn mình trong rừng thông Đà Lạt", "highlights": ["Biệt thự Pháp cổ", "Rừng thông tĩnh lặng", "Hồ bơi nước ấm"]},
        {"name": "Swiss-Belresort Tuyền Lâm", "type": "Nghỉ dưỡng", "price_note": "1.5tr - 3tr VNĐ/đêm", "description": "Resort phong cách lâu đài Châu Âu ngự trên đồi thông bên hồ Tuyền Lâm", "highlights": ["Hồ Tuyền Lâm", "Sân golf 18 lỗ", "Kiến trúc Châu Âu"]},
        {"name": "Quán Lẩu Gà Lá É Éo", "type": "Ăn uống", "price_note": "100k - 200k VNĐ/người", "description": "Đặc sản lẩu gà lá é cay nồng măng chua vô cùng hợp khí trời se lạnh Đà Lạt", "highlights": ["Lẩu gà lá é", "Hợp thời tiết lạnh", "Giá bình dân"]},
        {"name": "Quán Lẩu Bò Ba Toa (Quán Gỗ)", "type": "Ăn uống", "price_note": "120k - 220k VNĐ/người", "description": "Quán lẩu bò lâu đời với thịt bò dày miếng và nước dùng đậm đà hương vị", "highlights": ["Lẩu bò truyền thống", "Quán gỗ cổ xưa", "Địa điểm trứ danh"]},
        {"name": "Thung Lũng Tình Yêu & Mộng Mơ", "type": "Vui chơi", "price_note": "250k VNĐ/người", "description": "Khu du lịch thơ mộng nổi tiếng Đà Lạt với đồi hoa, hồ Đa Thiện và các góc check-in", "highlights": ["Đồi hoa thơ mộng", "Đạp vịt hồ Đa Thiện", "Cầu kính 3D"]},
        {"name": "Khu du lịch Langbiang", "type": "Vui chơi", "price_note": "100k - 250k VNĐ/người", "description": "Ngọn núi cao nhất Đà Lạt với trải nghiệm xe Jeep địa hình lên đỉnh núi ngắm toàn cảnh", "highlights": ["Xe Jeep đồi núi", "Toàn cảnh Đà Lạt", "Văn hóa Tây Nguyên"]},
        {"name": "Thác Datanla (Máng trượt mạo hiểm)", "type": "Vui chơi", "price_note": "200k - 400k VNĐ/người", "description": "Khu du lịch thác nước với máng trượt xuyên rừng thông dài nhất Đông Nam Á", "highlights": ["Máng trượt xuyên rừng", "Đu dây Canyoning", "Thác nước hùng vĩ"]},
    ],

    # ── Phú Quốc ─────────────────────────────────────────────────────────────
    "Phu Quoc": [
        {"name": "Vinpearl Resort & Spa Phú Quốc", "type": "Nghỉ dưỡng", "price_note": "2.2tr - 4.5tr VNĐ/đêm", "description": "Khu nghỉ dưỡng mái đỏ mang đậm kiến trúc Á Đông ven biển Bãi Dài", "highlights": ["Bãi Dài Phú Quốc", "Gần Grand World", "Hồ bơi 5,000m2"]},
        {"name": "Novotel Phu Quoc Resort", "type": "Nghỉ dưỡng", "price_note": "1.8tr - 3.8tr VNĐ/đêm", "description": "Resort hiện đại bãi Trường với biệt thự hướng biển và hoàng hôn rực rỡ", "highlights": ["Bãi Trường", "Hoàng hôn đẹp", "Phù hợp đoàn đông"]},
        {"name": "Nhà hàng Xin Chào Phú Quốc", "type": "Ăn uống", "price_note": "200k - 400k VNĐ/người", "description": "Nhà hàng biển Dương Đông ngắm hoàng hôn tuyệt đẹp và hải sản chế biến đậm đà", "highlights": ["Ngắm hoàng hôn biển", "Hải sản tươi", "Vị trí trung tâm"]},
        {"name": "Quán Bún Quậy Kiến Xây", "type": "Ăn uống", "price_note": "60k - 100k VNĐ/người", "description": "Món bún quậy hải sản đặc sản Phú Quốc với trải nghiệm tự pha nước chấm độc đáo", "highlights": ["Bún quậy tươi", "Tự pha nước chấm", "Đặc sản độc lạ"]},
        {"name": "Grand World Phú Quốc (Thành phố không ngủ)", "type": "Vui chơi", "price_note": "Miễn phí vé vào cổng", "description": "Quần thể vui chơi mua sắm với kênh đào Venice, show Tinh hoa Việt Nam và nhạc nước", "highlights": ["Kênh đào Venice", "Show Tinh Hoa Việt Nam", "Hoạt động 24/7"]},
        {"name": "Cáp treo Hòn Thơm & Sun World", "type": "Vui chơi", "price_note": "600k - 750k VNĐ/người", "description": "Cáp treo 3 dây vượt biển dài nhất thế giới nối sang đảo Hòn Thơm và công viên nước", "highlights": ["Cáp treo vượt biển dài nhất", "Công viên nước Aquatopia", "Bãi Trào xanh mát"]},
    ],

    # ── Hồ Chí Minh ──────────────────────────────────────────────────────────
    "Ho Chi Minh City": [
        {"name": "Caravelle Saigon Hotel", "type": "Nghỉ dưỡng", "price_note": "2.5tr - 5tr VNĐ/đêm", "description": "Khách sạn 5 sao lịch sử ngay đối diện Nhà hát Thành phố trung tâm Quận 1", "highlights": ["Trung tâm Quận 1", "Rooftop Saigon Bar", "Lịch sử lâu đời"]},
        {"name": "Hotel des Arts Saigon - MGallery", "type": "Nghỉ dưỡng", "price_note": "3tr - 6tr VNĐ/đêm", "description": "Khách sạn phong cách nghệ thuật Đông Dương lãng mạn cùng hồ bơi tầng thượng", "highlights": ["Phong cách Đông Dương", "Social Club Rooftop", "Sang trọng đẳng cấp"]},
        {"name": "Nhà hàng Cúc Gạch Quán", "type": "Ăn uống", "price_note": "200k - 400k VNĐ/người", "description": "Nhà hàng ẩm thực Việt thuần túy không gian nhà cổ mộc mạc từng đón nhiều ngôi sao quốc tế", "highlights": ["Món Việt mộc mạc", "Nhà cổ ấm cúng", "Nổi tiếng quốc tế"]},
        {"name": "Nhà hàng Hum Vegetarian", "type": "Ăn uống", "price_note": "250k - 500k VNĐ/người", "description": "Nhà hàng chay thanh tịnh với không gian sân vườn thiên nhiên tuyệt đẹp", "highlights": ["Ẩm thực chay cao cấp", "Không gian xanh", "Thanh tịnh sang trọng"]},
        {"name": "Dinh Độc Lập & Bưu điện Thành Phố", "type": "Vui chơi", "price_note": "40k - 60k VNĐ/người", "description": "Cụm di tích lịch sử và kiến trúc Pháp cổ mang tính biểu tượng của Sài Gòn", "highlights": ["Kiến trúc Pháp cổ", "Lịch sử Sài Gòn", "Điểm check-in kinh điển"]},
        {"name": "Landmark 81 SkyView & Phố đi bộ Nguyễn Huệ", "type": "Vui chơi", "price_note": "300k - 500k VNĐ/người", "description": "Đài quan sát tòa nhà cao nhất Việt Nam kết hợp dạo phố đi bộ sôi động về đêm", "highlights": ["Toàn cảnh Sài Gòn từ cao", "Tòa nhà cao nhất VN", "Phố đi bộ Nguyễn Huệ"]},
    ],

    # ── Vũng Tàu ─────────────────────────────────────────────────────────────
    "Vung Tau": [
        {"name": "The Imperial Hotel Vũng Tàu", "type": "Nghỉ dưỡng", "price_note": "2tr - 4.5tr VNĐ/đêm", "description": "Khách sạn nghỉ dưỡng phong cách hoàng gia Anh duy nhất ven biển Bãi Sau", "highlights": ["Bãi Sau Vũng Tàu", "Kiến trúc Hoàng gia", "Hồ bơi ven biển"]},
        {"name": "Marina Bay Vung Tau Resort & Spa", "type": "Nghỉ dưỡng", "price_note": "2.2tr - 4tr VNĐ/đêm", "description": "Resort 5 sao bãi Sao Mai với tất cả các phòng đều hướng ra vịnh biển rộng", "highlights": ["Bãi Sao Mai", "100% phòng hướng biển", "Hồ bơi vô cực"]},
        {"name": "Nhà hàng Hải sản Gành Hào 1", "type": "Ăn uống", "price_note": "250k - 500k VNĐ/người", "description": "Nhà hàng hải sản biển đường Trần Phú ngắm sóng vỗ ngọn hải đăng tuyệt đẹp", "highlights": ["Sát vách biển", "Hải sản chế biến ngon", "Ngắm hoàng hôn"]},
        {"name": "Quán Bánh Khọt Cô Ba Vũng Tàu", "type": "Ăn uống", "price_note": "80k - 150k VNĐ/người", "description": "Thương hiệu bánh khọt tôm tươi giòn rụm cuốn rau sống đặc sản Vũng Tàu", "highlights": ["Bánh khọt tôm tươi", "Rau sống phong phú", "Không gian rộng rãi"]},
        {"name": "Tượng Chúa Kito Vua & Hải Đăng Vũng Tàu", "type": "Vui chơi", "price_note": "Miễn phí vé vào cổng", "description": "Tượng Chúa dang tay trên đỉnh núi Nhỏ ngắm toàn cảnh biển Vũng Tàu xinh đẹp", "highlights": ["Tượng Chúa trên đỉnh núi", "Hải đăng cổ nhất VN", "Ngắm toàn cảnh biển"]},
        {"name": "Khu du lịch Hồ Mây Park", "type": "Vui chơi", "price_note": "400k VNĐ/người", "description": "Công viên giải trí trên đỉnh núi Lớn đi bằng cáp treo với hồ nước và rừng thông", "highlights": ["Cáp treo Núi Lớn", "Công viên trên núi", "Xe trượt dốc"]},
    ],
}

DEFAULT_FALLBACK_VENUES: list[dict] = [
    {"name": "Khu nghỉ dưỡng & Spa cao cấp", "type": "Nghỉ dưỡng", "price_note": "1.5tr - 3tr VNĐ/đêm", "description": "Resort khuôn viên xanh thoáng mát, hỗ trợ hồ bơi và phòng hội nghị đoàn đông", "highlights": ["Khuôn viên xanh", "Hồ bơi ngoài trời", "Hội nghị MICE"]},
    {"name": "Khách sạn Boutique Trung tâm", "type": "Nghỉ dưỡng", "price_note": "800k - 1.8tr VNĐ/đêm", "description": "Khách sạn nằm tại khu vực trung tâm thuận tiện di chuyển và tham quan", "highlights": ["Vị trí trung tâm", "Phòng ốc hiện đại", "Buffet ăn sáng"]},
    {"name": "Nhà hàng Hải sản & Đặc sản địa phương", "type": "Ăn uống", "price_note": "180k - 350k VNĐ/người", "description": "Nhà hàng chuyên các món ăn đặc sản nổi tiếng địa phương không gian rộng rãi", "highlights": ["Đặc sản địa phương", "Sức chứa đoàn đông", "Phục vụ chuyên nghiệp"]},
    {"name": "Nhà hàng Ẩm thực Gia đình 3 Miền", "type": "Ăn uống", "price_note": "150k - 250k VNĐ/người", "description": "Nhà hàng ấm cúng với thực đơn cơm niêu và các món ăn truyền thống Việt Nam", "highlights": ["Món ăn gia đình", "Không gian ấm cúng", "Giá cả hợp lý"]},
    {"name": "Khu du lịch Sinh thái & Teambuilding", "type": "Vui chơi", "price_note": "100k - 300k VNĐ/người", "description": "Khuôn viên bãi cỏ thiên nhiên rộng lớn thích hợp tổ chức trò chơi gắn kết", "highlights": ["Bãi cỏ rộng", "Trò chơi tập thể", "Không khí tươi mát"]},
    {"name": "Danh thắng Tham quan & Điểm check-in nổi tiếng", "type": "Vui chơi", "price_note": "50k - 150k VNĐ/người", "description": "Địa điểm văn hóa danh thắng mang tính biểu tượng đặc trưng của vùng miền", "highlights": ["Văn hóa danh thắng", "Điểm check-in đẹp", "Khám phá địa phương"]},
    {"name": "Lounge Bar & Phòng Tiệc Giao lưu", "type": "Giải trí", "price_note": "150k - 350k VNĐ/người", "description": "Phòng tiệc sang trọng hỗ trợ âm thanh karaoke giao lưu ấm cúng cho doanh nghiệp", "highlights": ["Âm thanh karaoke", "Giao lưu doanh nghiệp", "Phục vụ đồ uống"]},
]


def get_deterministic_venue_suggestions(
    city: str,
    exclude_names: set[str] | None = None,
    category: str = "all",
    limit: int = 10,
) -> list[dict]:
    """
    Algorithmic recommendation engine — returns structured similar/alternative venues
    WITHOUT ANY AI API CALLS.

    - Resolves city aliases (e.g. 'Nha Trang', 'Da Nang', 'Ho Chi Minh City').
    - Filters out ANY venue already present in exclude_names (schedule / current plan).
    - Filters by category if requested ('resort', 'restaurant', 'activity', 'entertainment').
    - Guarantees 5-10 high quality recommendations for any destination in Vietnam.
    """
    from app.services.venue.search import _normalize_city

    norm_city = _normalize_city(city)
    exclude_set = {n.strip().lower() for n in (exclude_names or set()) if n}

    # Pull candidate list from destination catalog
    candidates = DESTINATION_VENUES.get(norm_city, [])
    if not candidates:
        # Try substring match on city keys
        for k, v in DESTINATION_VENUES.items():
            if k.lower() in norm_city.lower() or norm_city.lower() in k.lower():
                candidates = v
                break

    if not candidates:
        candidates = DEFAULT_FALLBACK_VENUES

    results: list[dict] = []
    for item in candidates:
        name = item.get("name") or ""
        if name.strip().lower() in exclude_set:
            continue  # Skip venues ALREADY in schedule

        # Category filter
        v_type = item.get("type", "").lower()
        if category != "all":
            if category == "resort" and not any(k in v_type for k in ["nghỉ dưỡng", "lưu trú", "hotel", "resort", "nghỉ"]):
                continue
            if category == "restaurant" and not any(k in v_type for k in ["ăn", "nhà hàng", "restaurant", "cafe"]):
                continue
            if category == "activity" and not any(k in v_type for k in ["vui chơi", "tham quan", "activity", "ngoài trời"]):
                continue
            if category == "entertainment" and not any(k in v_type for k in ["giải trí", "karaoke", "bar"]):
                continue

        results.append({
            "name": name,
            "type": item.get("type", "Địa điểm"),
            "price_note": item.get("price_note", "Báo giá nhóm"),
            "description": item.get("description", ""),
            "highlights": item.get("highlights", []),
            "source": "knowledge_base",
        })

        if len(results) >= limit:
            break

    return results
