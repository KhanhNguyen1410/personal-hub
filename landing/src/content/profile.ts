export type PowerId = "learning" | "trading" | "studio" | "engine";

export interface Power {
  id: PowerId;
  name: string;
  line: string;
  body: string;
  state: string;
  /** What its picture shows. */
  picture: string;
}

const powers: Power[] = [
  {
    id: "learning",
    name: "Learning",
    line: "Nhớ hết những gì đã học.",
    body: "Bảng việc, ghi chú và một trợ lý trả lời dựa trên chính ghi chú của Khánh.",
    state: "Đang xây",
    picture: "Quyển sách mở với các thẻ ghi chú bay lên",
  },
  {
    id: "trading",
    name: "Trading",
    line: "Nhìn thị trường không chớp mắt.",
    body: "Bot theo dõi thị trường crypto, tính rủi ro và tập giao dịch trên giấy trước khi dùng tiền thật.",
    state: "Đang xây",
    picture: "Biểu đồ nến và đồng hồ",
  },
  {
    id: "studio",
    name: "Studio",
    line: "Biến ý tưởng thành video.",
    body: "Dây chuyền tạo và đăng video ngắn, từ kịch bản đến bản dựng cuối.",
    state: "Ra mắt sau",
    picture: "Bảng clapper quay phim",
  },
  {
    id: "engine",
    name: "Auto engine",
    line: "Làm việc khi chủ nhân ngủ.",
    body: "Bộ máy chạy quy trình tự động cho cả hub, và chỉ gọi Khánh khi cần duyệt.",
    state: "Đang xây",
    picture: "Hai bánh răng và tia sét",
  },
];

/** Every word about Khánh on the page; the components hold only the layout. */
export const profile = {
  name: "Khánh",
  role: "Lập trình viên",
  tagline: "Ban ngày viết phần mềm. Ban đêm dạy máy tự làm việc.",
  description:
    "Khánh, kỹ sư backend Java, đang tự xây Personal Hub: một hệ thống nhiều dịch vụ chạy thật, từ dòng code đầu tiên đến máy chủ.",
  origin: [
    { id: "antenna", text: "Năm 2021, tốt nghiệp Điện tử Viễn thông, Đại học Điện lực." },
    {
      id: "services",
      text: "Năm năm rèn backend Java, chuyên chia hệ thống lớn thành những dịch vụ nhỏ biết phối hợp.",
    },
    {
      id: "robot",
      text: "Rồi AI xuất hiện. Từ đó Khánh dựng những hệ thống tự chạy: máy lo phần lặp lại, người lo phần quyết định.",
    },
  ],
  powers,
  traits: [
    { label: "Sở trường", text: "Backend Java, microservices" },
    { label: "Vũ khí", text: "Claude Code và một bàn phím bền" },
    { label: "Đang luyện", text: "Python, Temporal, Ansible" },
    { label: "Nhiệm vụ", text: "Tự xây một hub chạy thật, từ dòng code đầu tiên đến máy chủ" },
  ],
  github: { text: "github.com/KhanhNguyen1410", href: "https://github.com/KhanhNguyen1410" },
} as const satisfies {
  origin: readonly { id: string; text: string }[];
  powers: Power[];
  [key: string]: unknown;
};
