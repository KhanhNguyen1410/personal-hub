# Đọc hiểu `ci.yml`: cú pháp GitHub Actions qua file thật của dự án

Mở `.github/workflows/ci.yml` bên cạnh rồi đọc theo thứ tự từ trên xuống. Đoạn trích ở đây đã rút gọn; file thật là bản đúng.

## 1. Bức tranh chung

Bốn tầng lồng nhau, nhớ được là đọc được mọi file CI:

```text
workflow (cả file)            chạy khi có event: push, pull_request
└── job (check, images...)    mỗi job một máy ảo MỚI, các job chạy song song
    └── step                  chạy lần lượt trong cùng máy đó
        ├── run:   một lệnh shell
        └── uses:  một action viết sẵn (giống gọi hàm trong thư viện)
```

Hai đường chạy của file này:

```text
Pull request:   7 job kiểm tra → check      images-trial (build + quét, không đăng)   ← chạy song song
Merge vào main: 7 job kiểm tra → check → images (build + quét + đăng) → release (dời nhãn staging) → VPS tự kéo về
```

| Trong `ci.yml` | JAVA≈ |
|---|---|
| job, `needs` | stage trong Jenkins và thứ tự giữa chúng |
| `uses: actions/checkout@...` | dependency Maven có ghim phiên bản |
| `with:` | tham số truyền vào hàm |
| `matrix` | `@ParameterizedTest`: một thân, nhiều bộ dữ liệu |
| `${{ ... }}` | `${...}` trong `application.yml`: thay giá trị trước khi chạy |

## 2. Năm điều về YAML cần biết trước

```yaml
branches: [main]          # danh sách viết một dòng
steps:                    # danh sách viết nhiều dòng, mỗi phần tử mở bằng "- "
  - run: make check
  - name: push            # MỘT phần tử có nhiều khoá: chỉ dòng đầu có "-"
    id: push
```

| Ký hiệu | Nghĩa |
|---|---|
| `run: \|` | giữ nguyên xuống dòng: viết nhiều lệnh, mỗi dòng một lệnh |
| `run: >-` | gộp các dòng thành **một** dòng: một lệnh dài cần ngắt cho dễ đọc |
| `&images` / `*images` | đặt tên cho một khối / dùng lại khối đó. `images` chép nguyên `strategy` của `images-trial` |
| `{ name: core, service: core }` | object viết một dòng, giống JSON |
| `# ...` | comment |

**Dễ sai:** YAML dùng thụt lề để chỉ quan hệ cha con. Thụt sai một mức là thành nghĩa khác, và không dùng được tab.

## 3. Phần đầu file: áp dụng cho mọi job

### `name` và `on`: khi nào chạy
```yaml
on:
  pull_request:          # mở PR, hoặc push thêm vào PR
  push:
    branches: [main]     # chỉ push vào main
```
Merge một PR chính là một lần push vào `main`. Vì vậy mỗi thay đổi chạy CI hai lần: một lần ở PR, một lần sau khi merge.
`pull_request:` để trống nghĩa là dùng mặc định, không phải viết thiếu.

### `permissions`: token được làm gì
```yaml
permissions:
  contents: read
```
GitHub cấp cho mỗi job một token tạm. Ở đây nó chỉ được đọc code. Đã khai báo một quyền thì mọi quyền không nhắc tới đều bị tắt.
Job `images` và `release` khai báo lại, thêm `packages: write` để đăng image. `permissions` ở job **thay hẳn** phần chung chứ không cộng thêm, nên hai
job đó phải viết lại cả `contents: read`.

### `concurrency`: hai lượt chạy gặp nhau
```yaml
concurrency:
  group: ${{ github.workflow }}-${{ github.ref }}
  cancel-in-progress: ${{ github.event_name == 'pull_request' }}
```
- `group` là tên khoá: các lượt cùng tên không chạy cùng lúc. Ở đây khoá theo nhánh hoặc theo PR.
- `cancel-in-progress` đúng thì push mới huỷ lượt cũ. PR chỉ cần kết quả của lần push cuối. Lượt trên `main` đang đăng image dở nên để nó chạy hết.
- **Hệ quả thực tế:** push thêm một commit vào PR đang chạy CI là mất cả lượt đó. Vì thế có lúc tôi giữ commit trên máy, chờ CI xong mới push.

### `defaults`: shell cho mọi `run`
```yaml
defaults:
  run:
    shell: bash
```
Trông thừa nhưng quan trọng: phải ghi rõ `bash` thì GitHub mới bật `pipefail`. Không có nó, trong `lệnh_hỏng | lệnh_tốt` bước vẫn xanh.

### `env`: biến môi trường
```yaml
env:
  REGISTRY: ghcr.io/khanhnguyen1410
```
Có thể đặt `env` ở ba mức: cả file, một job, một step. Mức hẹp hơn thắng. Có hai cách đọc:
- `$REGISTRY`: trong lệnh shell, do bash thay lúc chạy.
- `${{ env.REGISTRY }}`: trong YAML, ví dụ sau `with:`, do GitHub thay **trước** khi chạy.

## 4. Các job kiểm tra, và `check` ở cuối

Việc kiểm tra chia cho `changes`, `static`, `tests`, `coverage`, `stack`, `obs`, `paper`, mỗi job một máy. Vì sao chia như vậy: [ci-parallel.md](ci-parallel.md).

```yaml
check:
  needs: [changes, static, tests, coverage, stack, obs, paper]
  if: always()
  runs-on: ubuntu-latest
  timeout-minutes: 5
```
- `check` là tên job. Quy tắc bảo vệ `main` đòi đúng tên này, đổi tên là không merge được PR nào.
- `if: always()`: chạy cả khi có job đỏ, để báo đỏ. Không có nó thì `check` bị skip, và GitHub coi skip là đạt.
- `toJSON(needs)`: kết quả của mọi job thành một chuỗi JSON, `ci_verdict.py` đọc chuỗi đó.
- `runs-on`: loại máy ảo. Máy trống, dùng xong bị xoá.
- `timeout-minutes`: quá giờ thì huỷ, tránh lệnh bị treo.

### `uses` + `with`: gọi action viết sẵn
```yaml
- uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
  with:
    fetch-depth: 0
```
- `actions/checkout` là repo chứa action, sau `@` là phiên bản. Máy mới **chưa có code**, nên bước này gần như luôn đứng đầu.
- Ghim bằng SHA vì tag như `v7` có thể bị người khác dời sang code độc hại, SHA thì không. Comment `# v7.0.1` để người đọc biết là bản nào.
- `fetch-depth: 0` lấy toàn bộ lịch sử git (mặc định chỉ lấy một commit), vì bước quét bí mật cần đọc mọi commit cũ.

| Action | Việc |
|---|---|
| `setup-uv` | cài uv; `enable-cache: true` giữ thư viện đã tải cho lần sau |
| `setup-node` | cài Node theo số ghi trong `.nvmrc`, có cache npm |
| `upload-artifact` | giữ lại file sau khi máy bị xoá, tải về được từ trang của lượt chạy |

### Các bước `run`, qua các job

| Bước | Làm gì |
|---|---|
| `npm ci`, `uv sync --locked` | cài đúng bản trong file lock; lock lệch thì báo lỗi, không tự sửa |
| `pre-commit run --all-files` | chạy lại các hook, phòng khi ai đó commit mà bỏ qua hook |
| scan history for secrets | gitleaks tìm bí mật trong cả lịch sử git |
| `make check-static` | lint, type, ranh giới import, Ansible, phần web |
| `make coverage-part`, `make coverage-merge` | hai nửa của test Python, rồi gộp coverage và so ngưỡng |
| `hub_tools.env_file` | tạo `.env` cho máy CI, vì `.env` không nằm trong git |
| **`make pull-images`** | **mới:** tải trước image từ ngoài, hỏng thì thử lại (mục 8) |
| `make up`, `seed-*`, `db-provision` | dựng stack thật và nạp dữ liệu mẫu |
| `make smoke`, `make engine-smoke` | gọi stack thật qua gateway; giết worker giữa chừng để thử Temporal |
| `make e2e-up`, `make e2e` | dựng cấu hình cho e2e rồi lái trình duyệt thật bằng Playwright |
| `obs-up`, rồi `obs-smoke` hoặc `paper-smoke` | stack quan sát với sàn giả, thử cảnh báo (job `obs`) và lệnh giả lập (job `paper`) |

### `if: failure()`: chỉ chạy khi có bước hỏng
```yaml
- name: smoke stack logs
  if: failure()
  run: make obs-logs
```
Bình thường một bước đỏ thì các bước sau bị bỏ qua. `if: failure()` làm ngược lại, dùng để in log lấy manh mối trước khi máy bị xoá.

### Ba điều hay nhầm về step
- Mỗi `run` là một shell mới: `cd` và `export` ở bước trước **không** còn ở bước sau. File và container thì còn, vì vẫn cùng một máy.
- Khác job là khác máy: **không** còn gì cả. Muốn chuyển dữ liệu phải qua `outputs`, artifact hoặc registry.
- `name` chỉ để hiển thị. `id` mới là tên để chỗ khác tham chiếu tới.

## 5. Job `images-trial`: build thử ở PR

```yaml
images-trial:
  if: github.event_name == 'pull_request'
  strategy: &images
    fail-fast: false
    matrix:
      image:
        - { name: core, dockerfile: deploy/docker/service.Dockerfile, service: core }
        - { name: web, dockerfile: web/Dockerfile }
```
- `if` ở mức job: sai điều kiện thì cả job được ghi là *skipped*. Trong `if` không cần bọc `${{ }}`.
- `matrix.image` có 6 phần tử nên GitHub tạo **6 job chạy song song**. Trong mỗi job, `${{ matrix.image.name }}` là tên của phần tử đó.
- `fail-fast: false`: một image hỏng thì năm cái kia vẫn chạy tiếp, để biết hết lỗi trong một lượt.
- Phần tử không có `service` thì `${{ matrix.image.service }}` là chuỗi rỗng, không báo lỗi. Tiện, nhưng **gõ sai tên cũng im lặng** như vậy.

```yaml
- uses: ./.github/actions/build-image
  with:
    tag: ${{ env.REGISTRY }}/personal-hub-${{ matrix.image.name }}:${{ github.sha }}
```
`uses` bắt đầu bằng `./` là action nằm ngay trong repo, nên phải `checkout` trước. `github.sha` là commit đang chạy; ở PR đó là một commit merge tạm
do GitHub tạo, không phải commit cuối trên nhánh của mình.

## 6. Job `images`: build và đăng

```yaml
images:
  needs: check
  if: github.event_name == 'push' && github.ref == 'refs/heads/main'
```
`needs: check` là phải chờ `check` **xanh**. `check` đỏ thì `images` và `release` không chạy, nên code hỏng không lên được VPS.

### Truyền dữ liệu sang job khác: `outputs`
Có ba mắt xích, thiếu một là job sau nhận chuỗi rỗng:
```yaml
outputs:                                    # 2. job công bố ra ngoài
  core: ${{ steps.push.outputs.core }}
steps:
  - name: push
    id: push                                # tên để dòng trên gọi tới
    run: |
      echo "$NAME=$digest" >> "$GITHUB_OUTPUT"   # 1. step ghi ten=giatri vào file này
# 3. job `release` đọc bằng needs.images.outputs
```

### Bí mật
```yaml
env:
  TOKEN: ${{ secrets.GITHUB_TOKEN }}
run: docker login ghcr.io --username "$GITHUB_ACTOR" --password-stdin <<< "$TOKEN"
```
- `secrets.GITHUB_TOKEN` do GitHub tự tạo cho từng job và hết hạn khi job xong. Không ai phải cất nó ở đâu.
- Đưa qua `env` rồi dùng `"$TOKEN"`, không viết thẳng `${{ }}` vào `run`. GitHub thay `${{ }}` bằng chữ **trước** khi bash đọc, nên giá trị chứa lệnh sẽ bị
  chạy như lệnh, giống SQL injection. `env` thì giống `PreparedStatement`.
- `<<<` đưa chuỗi vào stdin, để token không hiện trong danh sách tham số của tiến trình.
- Bước này đứng **sau** build và quét: code tải từ npm hay PyPI không có lúc nào chạy khi máy đã đăng nhập registry.
- `persist-credentials: false` ở `checkout` cũng vì lý do đó: không để token nằm lại trong `.git`.

## 7. Job `release`: báo cho VPS biết có bản mới

1. `write the manifest`: gom digest của 6 image vào một file. `toJSON(...)` đổi cả object `outputs` thành một chuỗi JSON.
2. `docker build`, rồi `publish the release`: đóng file đó thành một image nhỏ, đăng theo commit.
3. `point staging at this release`: dời nhãn `:staging` sang bản này. VPS theo dõi đúng nhãn đó, nên bước này phải nằm cuối.

Bước 3 so commit của mình với đầu `main` trước. Nếu `main` đã đi tiếp thì dừng: chạy lại một lượt cũ không kéo staging lùi được. `::notice::` in một ghi chú lên
trang của lượt chạy.

## 8. Phần mới thêm: `make pull-images`

- **Chuyện đã xảy ra (26/12/2026):** Docker Hub trả `502 Bad Gateway` khi `make obs-up` tải Grafana. `docker compose up` bỏ cuộc ngay ở lỗi đầu tiên, mất cả lượt CI.
- **Cách sửa:** một bước tải trước mọi image từ ngoài. Hỏng thì chờ 15, 30, rồi 60 giây và thử lại, tối đa 4 lần. Khi `make up` chạy, image đã có sẵn trên máy.
- **Ba tham số của `docker compose pull`:** `--profile "*"` lấy mọi profile; `--ignore-buildable` bỏ qua image mình tự build; `--policy missing` chỉ tải thứ chưa có,
  nên lần thử sau không tải lại từ đầu.
- **Vì sao nằm sau `env_file`:** Compose phải đọc `.env` mới hiểu được file cấu hình.
- **Vì sao logic nằm ở `hub_tools/pull_images.py`:** YAML không có unit test. Để trong Python thì thử được trường hợp registry hỏng 2 lần rồi sống lại mà không cần registry hỏng thật.
- **`timeout-minutes` của `stack`, `obs`, `paper`** có chừa tối đa 10 phút cho các lần thử lại.
- **Chưa che được:** image nền trong Dockerfile (`FROM python`, `FROM node`) và image mà test Python tự tải. Docker Hub hỏng đúng lúc đó thì CI vẫn đỏ, chạy lại bằng tay.

## 9. Hai action trong repo

`.github/actions/setup` cài Python, và Node nếu `node: "true"`; các job kiểm tra dùng chung. Dưới đây là `.github/actions/build-image`.

`images-trial` và `images` cùng cần build rồi quét, nên phần chung tách ra đây, giống tách một private method.
```yaml
inputs:
  tag:
    required: true          # tham số bắt buộc
  service:
    default: ""             # tham số tuỳ chọn
runs:
  using: composite          # action ghép từ các step thường
  steps:
    - name: build
      shell: bash           # trong composite action, mỗi `run` BẮT BUỘC ghi shell
      env:
        TAG: ${{ inputs.tag }}
```
Phần `scan` lưu image ra file `.tar` rồi cho trivy đọc. Có lỗ hổng CRITICAL đã có bản vá thì `--exit-code 1` làm bước đỏ.

## 10. Bảng tra nhanh

| Viết | Là gì |
|---|---|
| `github.sha`, `github.ref`, `github.event_name` | thông tin của lượt chạy, dùng trong YAML |
| `$GITHUB_SHA`, `$GITHUB_REPOSITORY` | cùng loại thông tin, dùng trong shell |
| `matrix.x`, `inputs.x`, `secrets.X`, `env.X` | giá trị của matrix, tham số action, bí mật, biến |
| `steps.<id>.outputs.x` | kết quả của step trước, cùng job |
| `needs.<job>.outputs.x` | kết quả của job trước |
| `success()`, `failure()`, `always()` | điều kiện trong `if` |

**Khi CI đỏ:** `gh run list`, rồi `gh run view <id> --log-failed`. Hỏng vì mạng thì `gh run rerun <id> --failed` chỉ chạy lại job hỏng.

## 11. Tự kiểm

1. Vì sao ở PR thì job `images` hiện *skipped*?
2. Đổi `needs: check` thành không có `needs` thì chuyện gì xảy ra với VPS khi test đỏ?
3. Thêm service thứ bảy thì phải sửa những chỗ nào trong file này?

<details><summary>Đáp án</summary>

1. Vì `if` đòi event là `push` vào `main`. Ở PR, `images-trial` làm phần build thử thay cho nó.
2. Image của code hỏng vẫn được đăng, `release` dời nhãn `:staging`, và VPS tự cài bản hỏng. `needs` chính là cái cổng.
3. Một dòng trong `matrix` (job `images` dùng lại qua `*images`) và một dòng trong `outputs` của `images`. Ngoài file này còn `IMAGES` trong
   `release_manifest.py`. Quên thì `test_ci_workflow.py` đỏ.

</details>
