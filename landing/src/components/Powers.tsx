import { useState } from "react";
import type { Power, PowerId } from "../content/profile";

interface PowerCard extends Power {
  image: string;
}

/**
 * Four powers, one on show.
 * LEARN: cả bốn có sẵn trong HTML, ba cái mang `hidden`. Chỉ render cái đang chọn thì chữ của ba cái
 * kia chỉ tồn tại trong JavaScript, và máy tìm kiếm không thấy.
 */
export default function Powers({ powers }: { powers: PowerCard[] }) {
  const [shown, setShown] = useState<PowerId | undefined>(powers[0]?.id);
  return (
    <div className="powers">
      <div className="powers__names">
        {powers.map(({ id, name }) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === shown}
            aria-controls={`power-${id}`}
            onClick={() => setShown(id)}
          >
            <svg width="26" height="30" viewBox="0 0 38 42" data-power={id} aria-hidden="true">
              <path d="M19 2l16 9.5v19L19 40 3 30.5v-19z" />
            </svg>
            {name}
          </button>
        ))}
      </div>
      {powers.map((power) => (
        <section
          key={power.id}
          id={`power-${power.id}`}
          className="power"
          data-power={power.id}
          hidden={power.id !== shown}
          aria-label={power.name}
        >
          <img src={power.image} alt={power.picture} width="560" height="520" loading="lazy" />
          <div className="power__card">
            <h3 className="power__name">{power.name}</h3>
            <p className="power__line">{power.line}</p>
            <p>{power.body}</p>
            <p className="power__state">{power.state}</p>
          </div>
        </section>
      ))}
    </div>
  );
}
