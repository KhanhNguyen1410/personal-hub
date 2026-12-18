export function ModuleMissing() {
  return (
    <section data-testid="module-missing">
      <h1>Module chưa có giao diện</h1>
      <p>
        Service này đã đăng ký trong registry nhưng chưa có thư mục giao diện trong web/src/modules.
      </p>
    </section>
  );
}
