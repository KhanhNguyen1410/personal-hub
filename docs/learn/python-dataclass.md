# Python: dataclass · Ghi chú học tập

> Bài học với skill `python-tutor`. Bài tập: class `Watchlist`, danh sách cặp tiền bất biến, tối đa `max_symbols` cặp.

## Bước 1: khai báo field

```python
name: str
symbols: tuple[str, ...] = ()
max_symbols: int = 3
```

- **Việc của bước này:** `@dataclass` đọc các dòng này để sinh `__init__`, `__repr__`, `__eq__`. Không viết constructor.
- **`tuple[str, ...]`**: tuple dài bao nhiêu cũng được, mọi phần tử là `str`. `tuple[str]` là tuple có đúng một phần tử.
- **Vì sao không dùng `list`:** `list` không hash được, và `= []` bị `@dataclass` từ chối. `()` bất biến nên làm default được.

## Bước 2: tạo bản mới có thêm một cặp

```python
def add(self, symbol: str) -> Watchlist:
    return replace(self, symbols=(*self.symbols, symbol))
```

- **Việc của bước này:** trả về object mới; object frozen không gán lại field được.
- **`(*self.symbols, symbol)`** trải tuple cũ ra rồi thêm một phần tử. JAVA≈: `Stream.concat(...).toList()`.
- **`replace`** chép các field còn lại. JAVA≈: `toBuilder().symbols(...).build()`.
- **`self`** phải khai báo tường minh. JAVA≈: `this`.

## Bước 3: chặn khi đã đầy

```python
if len(self.symbols) >= self.max_symbols:
    raise WatchlistFull(f"{self.name}: at most {self.max_symbols} symbols")
```

- **Việc của bước này:** kiểm tra trước, trả kết quả sau (guard clause), nên không cần `else`.

## Bước 4: cặp đã có

```python
if symbol in self.symbols:
    return self
```

- **Việc của bước này:** gọi lại với cùng cặp thì không đổi gì. `in` trên tuple giống `List.contains`.
- **Đặt trước bước 3.** Đặt sau thì danh sách đầy mà thêm lại cặp đã có sẽ báo `WatchlistFull`, dù không cần thêm chỗ nào.
- **`return self` an toàn** vì object bất biến: hai nơi giữ chung một object cũng không sửa được của nhau.
- **Cách khác là raise**, hợp khi thêm trùng chắc chắn là lỗi của bên gọi.
