import { useEffect, useState } from 'react';

type Player = {
  id: string;
  first_name: string;
  last_name: string;
  username: string;
  cards_count: number;
};

type AuthResponse = {
  ok: boolean;
  player: Player;
};

type ScreenState =
  | { status: 'loading' }
  | { status: 'ready'; player: Player }
  | { status: 'error'; message: string };

export default function App() {
  const [screen, setScreen] = useState<ScreenState>({ status: 'loading' });

  useEffect(() => {
    const telegram = window.Telegram?.WebApp;

    if (!telegram?.initData) {
      setScreen({
        status: 'error',
        message: 'Открой игру через Telegram-бота, чтобы мы могли проверить твой аккаунт.',
      });
      return;
    }

    telegram.ready();
    telegram.expand();

    let cancelled = false;

    fetch('/api/auth/telegram', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ init_data: telegram.initData }),
    })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) {
          throw new Error(body.detail || 'Не удалось выполнить авторизацию.');
        }
        return body as AuthResponse;
      })
      .then((body) => {
        if (!cancelled) setScreen({ status: 'ready', player: body.player });
      })
      .catch((error: unknown) => {
        const message = error instanceof Error ? error.message : 'Неизвестная ошибка авторизации.';
        if (!cancelled) setScreen({ status: 'error', message });
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <main className="app-shell">
      <div className="ambient ambient-one" />
      <div className="ambient ambient-two" />

      <header className="topbar">
        <div className="brand-mark" aria-hidden="true">
          <span>✦</span>
        </div>
        <div className="brand-copy">
          <span className="brand-kicker">BAT COLLECTION</span>
          <span className="brand-name">CARD ARENA</span>
        </div>
        <div className="online-indicator"><span /> MINI APP</div>
      </header>

      {screen.status === 'loading' && (
        <section className="status-panel" aria-live="polite">
          <div className="loader-emblem">✦</div>
          <p className="eyebrow">ПОДГОТОВКА К АРЕНЕ</p>
          <h1>Проверяем аккаунт</h1>
          <p className="muted">Связываемся с твоим профилем коллекционера…</p>
          <div className="loading-line"><span /></div>
        </section>
      )}

      {screen.status === 'error' && (
        <section className="status-panel error-panel" aria-live="polite">
          <div className="status-icon">!</div>
          <p className="eyebrow">НЕ УДАЛОСЬ ВОЙТИ</p>
          <h1>Доступ к арене закрыт</h1>
          <p className="muted">{screen.message}</p>
          <p className="hint">После запуска бота командой /start вернись сюда и открой Mini App ещё раз.</p>
        </section>
      )}

      {screen.status === 'ready' && (
        <>
          <section className="welcome-section">
            <div className="welcome-copy">
              <p className="eyebrow"><span className="eyebrow-line" /> ТВОЯ СЛЕДУЮЩАЯ БИТВА НАЧИНАЕТСЯ ЗДЕСЬ</p>
              <h1>Добро пожаловать,<br /><span>{screen.player.first_name}</span></h1>
              <p className="welcome-subtitle">Собери колоду. Найди соперника. Докажи, что ты достоин арены.</p>
              <div className="player-chip">
                <span className="player-chip-icon">♜</span>
                <span>ПРОФИЛЬ КОЛЛЕКЦИОНЕРА</span>
                <b>ПОДКЛЮЧЁН</b>
              </div>
            </div>

            <div className="hero-art" aria-hidden="true">
              <div className="orbit orbit-outer" />
              <div className="orbit orbit-inner" />
              <div className="rune rune-top">✧</div>
              <div className="rune rune-left">✦</div>
              <div className="rune rune-right">✧</div>
              <div className="hero-card card-back">
                <div className="card-inner"><span className="card-glyph">♜</span></div>
              </div>
              <div className="hero-card card-front">
                <div className="card-inner"><span className="card-glyph">⚔</span><span className="card-caption">THE ARENA</span></div>
              </div>
            </div>
          </section>

          <section className="menu-section">
            <div className="section-heading">
              <div>
                <p className="eyebrow">ВЫБЕРИ СВОЙ ПУТЬ</p>
                <h2>Главное меню</h2>
              </div>
              <span className="chapter-label">ГЛАВА I · НАЧАЛО</span>
            </div>

            <div className="menu-grid">
              <button className="menu-card battle-card" type="button" disabled aria-disabled="true">
                <span className="menu-icon battle-icon">⚔</span>
                <span className="menu-card-copy">
                  <span className="menu-card-title">Поиск игры</span>
                  <span className="menu-card-description">Найди достойного противника</span>
                </span>
                <span className="coming-soon">СКОРО</span>
                <span className="menu-arrow">↗</span>
              </button>

              <button className="menu-card collection-card" type="button" disabled aria-disabled="true">
                <span className="menu-icon collection-icon">▤</span>
                <span className="menu-card-copy">
                  <span className="menu-card-title">Коллекция</span>
                  <span className="menu-card-description">Твои карты и будущие колоды</span>
                </span>
                <span className="coming-soon">СКОРО</span>
                <span className="menu-arrow">↗</span>
              </button>
            </div>
          </section>

          <footer className="footer">
            <span>ТВОЯ КОЛЛЕКЦИЯ · ТВОЯ ИСТОРИЯ</span>
            <span className="footer-divider" />
            <span>ПРОЕКТ В РАЗРАБОТКЕ</span>
          </footer>
        </>
      )}
    </main>
  );
}
