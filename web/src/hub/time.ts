import { useEffect, useState } from "react";

const ZONE = "Asia/Ho_Chi_Minh";
const SECOND_MS = 1000;

// LEARN: tạo Intl.DateTimeFormat tốn hơn hẳn việc gọi format(), nên tạo một lần rồi dùng lại.
// JAVA≈: DateTimeFormatter để `static final`.
const DAY = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE }); // en-CA writes YYYY-MM-DD
const HEADING = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  weekday: "long",
  day: "numeric",
  month: "long",
});

/** The day in Vietnam as `YYYY-MM-DD`, the shape of the API's dates, whatever zone the machine is in. */
export function vietnamDay(now: Date): string {
  return DAY.format(now);
}

/** "Thứ Bảy, 26 tháng 12" */
export function dayHeading(now: Date): string {
  return HEADING.format(now);
}

/** The time, renewed every second. */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), SECOND_MS);
    return () => clearInterval(timer);
  }, []);
  return now;
}

/**
 * Today's value of `format`, right again after midnight on a page left open.
 * LEARN: state là chuỗi, và React bỏ qua setState có giá trị y như cũ. Nên đồng hồ gõ mỗi giây mà
 * component chỉ render lại một lần mỗi ngày.
 */
export function useDay(format: (now: Date) => string): string {
  const [day, setDay] = useState(() => format(new Date()));
  useEffect(() => {
    const timer = setInterval(() => setDay(format(new Date())), SECOND_MS);
    return () => clearInterval(timer);
  }, [format]);
  return day;
}
