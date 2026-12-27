import { useEffect, useState } from "react";

const ZONE = "Asia/Ho_Chi_Minh";
const SECOND_MS = 1000;
const DAY_MS = 86_400_000;
const YEAR_LENGTH = 4;

// LEARN: tạo Intl.DateTimeFormat tốn hơn hẳn việc gọi format(), nên tạo một lần rồi dùng lại.
// JAVA≈: DateTimeFormatter để `static final`.
const DAY = new Intl.DateTimeFormat("en-CA", { timeZone: ZONE }); // en-CA writes YYYY-MM-DD
const HEADING = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  weekday: "long",
  day: "numeric",
  month: "long",
});

const CLOCK = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  hour: "2-digit",
  minute: "2-digit",
});
const DATE = new Intl.DateTimeFormat("vi-VN", { timeZone: ZONE, day: "numeric", month: "long" });
const DATE_WITH_YEAR = new Intl.DateTimeFormat("vi-VN", {
  timeZone: ZONE,
  day: "numeric",
  month: "long",
  year: "numeric",
});

/** The day in Vietnam as `YYYY-MM-DD`, the shape of the API's dates, whatever zone the machine is in. */
export function vietnamDay(now: Date): string {
  return DAY.format(now);
}

/** "Thứ Bảy, 26 tháng 12" */
export function dayHeading(now: Date): string {
  return HEADING.format(now);
}

/** "Hôm nay, 19:40", "Hôm qua", "23 tháng 12", or with its year when that is not this year. */
export function whenText(at: string, now: Date): string {
  const then = new Date(at);
  const day = vietnamDay(then);
  if (day === vietnamDay(now)) return `Hôm nay, ${CLOCK.format(then)}`;
  if (day === vietnamDay(new Date(now.getTime() - DAY_MS))) return "Hôm qua";
  const sameYear = day.slice(0, YEAR_LENGTH) === vietnamDay(now).slice(0, YEAR_LENGTH);
  return (sameYear ? DATE : DATE_WITH_YEAR).format(then);
}

/** Like `whenText`, but always with the hour: "Hôm qua, 19:40". */
export function momentText(at: string, now: Date): string {
  const text = whenText(at, now);
  const clock = CLOCK.format(new Date(at));
  return text.endsWith(clock) ? text : `${text}, ${clock}`;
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
