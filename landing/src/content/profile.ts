// Bản nháp do Claude viết từ spec §0; Khánh sửa nội dung thật sau (không chặn P1).
export interface Section {
  title: string;
  items: { label: string; text: string; href?: string }[];
}

export const profile = {
  name: "Khánh",
  tagline: "Kỹ sư backend, đang dựng thành phố của riêng mình.",
  intro:
    "Năm năm viết Java microservices. Giờ tôi xây Personal Hub: một hệ thống nhiều service chạy thật, để học Python, React và cách vận hành từ máy cá nhân lên production.",
  sections: <Section[]>[
    {
      title: "Kỹ năng",
      items: [
        { label: "Backend", text: "Java, Spring, microservices; đang học Python (FastAPI)." },
        { label: "Frontend", text: "React, TypeScript; đang học." },
        { label: "Vận hành", text: "Docker, Traefik, PostgreSQL; sắp tới Temporal và Ansible." },
      ],
    },
    {
      title: "Dự án",
      items: [
        {
          label: "Personal Hub",
          text: "Gateway, dịch vụ đăng nhập tự dựng (OIDC rút gọn), menu động theo từng service. Trang bạn đang xem là một phần của nó.",
        },
      ],
    },
    {
      title: "Liên hệ",
      items: [
        {
          label: "GitHub",
          text: "github.com/KhanhNguyen1410",
          href: "https://github.com/KhanhNguyen1410",
        },
      ],
    },
  ],
};
