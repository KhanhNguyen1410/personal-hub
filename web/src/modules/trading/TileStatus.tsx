import { useAccount } from "./api";

export function TileStatus() {
  const account = useAccount();
  if (account.data) return `${account.data.positions.length} vị thế giả lập đang mở`;
  return account.isError ? "Không đọc được số liệu" : "Đang tải…";
}
