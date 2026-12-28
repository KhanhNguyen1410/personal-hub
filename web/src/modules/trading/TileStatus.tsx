import { markStale } from "../../hub/ui/Stale";
import { useAccount } from "./api";

export function TileStatus() {
  const account = useAccount();
  if (account.data) {
    const count = account.data.positions.length;
    return markStale(`${count} vị thế giả lập đang mở`, account.isError);
  }
  return account.isError ? "Không đọc được số liệu" : "Đang tải…";
}
