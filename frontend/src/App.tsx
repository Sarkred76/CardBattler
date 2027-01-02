import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';

type Player = {
  id: string;
  first_name: string;
  last_name: string;
  username: string;
  cards_count: number;
};

type Card = {
  id: number;
  title: string;
  rarity: string;
  media_type: string;
  image_url: string;
  count: number;
  value?: number;
  attack?: number;
  hp?: number;
  stats_available?: boolean;
  hero_health?: number;
  unavailable?: boolean;
  effects?: Array<{ type?: string; enabled?: boolean; description?: string; [key: string]: unknown }>;
};

type BattleCard = { id: number; media_type?: string; hand_instance_key?: string; unit_instance_id?: string; title: string; rarity: string; image_url: string; value: number; attack: number; hp: number; can_attack?: boolean; attacks_remaining?: number; shield_active?: boolean; shield_break_event_id?: number | null; transform_event_id?: number | null; burn_remaining?: number; invulnerable_active?: boolean; rebirth_available?: boolean; rebirth_event_id?: number | null; black_lantern_event_id?: number | null; mind_control_skip_active?: boolean; effects?: Array<{ type?: string; enabled?: boolean; description?: string; [key: string]: unknown }>; has_defender?: boolean };
type PendingBattlePlay = { cardId: number; insertIndex: number; targetKind: 'ally' | 'enemy' | 'mind_control' | 'soul_possession' | 'copy'; allyTargetUnitId?: string; enemyTargetUnitId?: string; mindControlTargetUnitId?: string; soulPossessionTargetUnitId?: string; copyTargetUnitId?: string; copyTargetSide?: 'ally' | 'enemy' };
type HeroAbility = { id: string; name: string; icon: string; cost: number; resource?: 'charges' | 'health'; mode: 'target' | 'click' | 'passive'; passive: boolean; description: string; enabled: boolean; used_this_turn: boolean; can_use: boolean };
type AbilityInspection = { id?: string; name: string; icon: string; cost?: number; passive?: boolean; description: string; kind?: string };
type BattleInfo = {
  lobby_id: string;
  player: { name: string; photo_url: string; photo_media_type?: string; health: number; max_health?: number; hero_ability?: { id: string; name: string; cost: number; enabled: boolean; used_this_turn: boolean; can_use: boolean } | null; hero_abilities?: HeroAbility[] };
  opponent: { name: string; photo_url: string; photo_media_type?: string; health: number; max_health?: number; hand_count: number; hero_ability?: { id: string; name: string; cost: number; enabled: boolean; used_this_turn: boolean; can_use: boolean } | null; hero_abilities?: HeroAbility[] };
  hand: BattleCard[];
  player_hand_count?: number;
  is_spectator?: boolean;
  spectator_perspective_id?: string;
  spectator_perspective_name?: string;
  played_cards: BattleCard[];
  opponent_played_cards: BattleCard[];
  deck_remaining: number;
  charges: number;
  max_charges: number;
  is_my_turn: boolean;
  turn_player_name: string;
  first_player_name: string;
  is_first_player: boolean;
  turn_started_at: number;
  turn_seconds_remaining: number;
  turn_duration_seconds: number;
  clockmaker_active?: boolean;
  clockmaker_reveal?: { event_id: number; cards: Array<{ id: number; owner_side: 'player' | 'opponent'; owner_name: string; title: string; rarity: string; image_url: string; media_type?: string; attack: number; hp: number }> } | null;
  last_mind_control?: { event_id: number; target_side: 'player' | 'opponent'; target_unit_id: string; source_side: 'player' | 'opponent' } | null;
  last_soul_possession?: { event_id: number; source_side: 'player' | 'opponent'; target_side: 'player' | 'opponent'; target_unit_id: string; source_card: BattleCard } | null;
  last_giant_slayer?: { event_id: number; source_side: 'player' | 'opponent'; target_side: 'player' | 'opponent'; victim_unit_id: string; victim_reborn: boolean; source_card: BattleCard; victim_card: BattleCard } | null;
  last_luck?: { event_id: number; source_side: 'player' | 'opponent'; lucky: boolean; attack_before: number; hp_before: number; attack_after: number; hp_after: number; source_card: BattleCard } | null;
  game_started: boolean;
  both_players_ready: boolean;
  last_burned_card?: (BattleCard & { event_id: number }) | null;
  last_fatigue_damage?: { damage: number; event_id: number } | null;
  last_discharge?: { event_id: number; target?: string } | null;
  last_summon?: { event_id: number; owner_id: string; source_unit_id: string; summoned_unit_id: string; card_id: number } | null;
  last_resistance_summon?: { event_id: number; summons: Array<{ owner_id: string; unit_id: string; card_id: number }> } | null;
  last_ally_shield?: { event_id: number; owner_id: string; target_unit_id: string } | null;
  last_hero_effects?: Array<{ event_id: number; effect: 'damage' | 'heal'; amount: number; target: 'player' | 'opponent' }>;
  last_hero_ability?: { event_id: number; source_player_id: string; target_type: 'card' | 'hero' | 'none'; target_side: 'player' | 'opponent'; target_unit_id?: string | null; ability_id?: string; effect?: string; affected_unit_ids?: string[]; revived_unit_ids?: string[]; shield_break_unit_ids?: string[]; dodge_unit_ids?: string[]; shield_broken?: boolean; dodged?: boolean; reborn?: boolean } | null;
  last_attack?: (BattleCard & { event_id: number; attacker_id: string; attacker_unit_id?: string; target_type: 'card' | 'hero'; target_card_id?: number | null; target_unit_id?: string | null; shield_break_unit_ids?: string[]; dodge_card_ids?: number[]; mercenary_card_ids?: number[]; dodge_unit_ids?: string[]; mercenary_unit_ids?: string[]; area_damage_unit_ids?: string[] }) | null;
};
function getHandInstanceKey(card: BattleCard, index: number): string {
  return card.hand_instance_key || `${card.id}:${index}`;
}

type SpectatorMatch = {
  lobby_id: string;
  player1_name: string;
  player2_name: string;
  player1_photo_url: string;
  player2_photo_url: string;
  turn_player_name: string;
  started_at: number;
  turn_started_at: number;
  player1_units_count: number;
  player2_units_count: number;
};
type AuthResponse = { ok: boolean; player: Player };
type ScreenState =
  | { status: 'loading' }
  | { status: 'ready'; player: Player }
  | { status: 'error'; message: string };

type ScreenOrientationLockApi = {
  lock?: (orientation: 'landscape') => Promise<void>;
  unlock?: () => void;
};

function getScreenOrientationLockApi(): ScreenOrientationLockApi | undefined {
  return (window.screen as unknown as { orientation?: ScreenOrientationLockApi }).orientation;
}

type TelegramBattleViewport = {
  isFullscreen?: boolean;
  requestFullscreen?: () => Promise<void> | void;
  exitFullscreen?: () => Promise<void> | void;
  lockOrientation?: () => void;
  unlockOrientation?: () => void;
  expand?: () => void;
  setHeaderColor?: (color: string) => void;
  setBackgroundColor?: (color: string) => void;
  setBottomBarColor?: (color: string) => void;
  onEvent?: (eventName: string, handler: () => void) => void;
  offEvent?: (eventName: string, handler: () => void) => void;
};

function getTelegramBattleViewport(): TelegramBattleViewport | undefined {
  return (window as unknown as { Telegram?: { WebApp?: TelegramBattleViewport } }).Telegram?.WebApp;
}

// The portrait fallback rotates the whole landscape battlefield by +90deg.
// Drag ghosts are children of that transformed surface, so pointer coordinates
// must be converted back to the battlefield's unrotated coordinate space.
function toBattleLocalPointer(clientX: number, clientY: number) {
  const portraitFallback = window.matchMedia('(orientation: portrait)').matches
    && !window.matchMedia('(hover: hover) and (pointer: fine)').matches;
  if (!portraitFallback) return { x: clientX, y: clientY };
  return { x: clientY, y: window.innerWidth - clientX };
}

function getBattleNameFontSize(name: string): string {
  const length = Math.max(Array.from(String(name || '').trim()).length, 1);
  return `${Math.max(4.1, Math.min(14, 165 / length))}px`;
}

function getRarityFrameClass(rarity?: string): string {
  const value = String(rarity || '').trim().toLowerCase();
  if (!value || value.includes('limited') || value.includes('highlight')) return '';
  if (value.includes('legendary')) return ' rarity-frame rarity-frame-legendary';
  if (value.includes('epic')) return ' rarity-frame rarity-frame-epic';
  if (value.includes('rare')) return ' rarity-frame rarity-frame-rare';
  if (value.includes('common')) return ' rarity-frame rarity-frame-common';
  return '';
}

const COLLECTION_PAGE_SIZE = 6;
const HERO_PAGE_SIZE = 3;
const DICTIONARY_PAGE_SIZE = 3;
const RARITY_ORDER = [
  'Common', 'Rare', 'Rare Team-up', 'Epic', 'Epic Team-up',
  'Legendary', 'Legendary Team-up', 'Highlight', 'Limited',
];

// Keep this list in sync with the effect handlers implemented by the backend.
const ABILITY_DICTIONARY = [
  {
    type: 'defender',
    name: 'Защитник',
    icon: '🛡',
    description: 'Пока эта карта находится на поле боя, противник может атаковать только карты с этой способностью. Если Защитников несколько, противник сам выбирает любого из них. Герой и остальные карты защищены, пока не будут уничтожены все Защитники.',
    timing: 'Постоянный эффект: действует всё время, пока карта находится на поле боя.',
  },
  {
    type: 'on_play_draw', name: 'При розыгрыше', dictionaryName: '▶ При розыгрыше', icon: '▶',
    description: 'Значок ▶ обозначает эффект, который срабатывает при розыгрыше карты. Он указывает момент активации эффекта, а не конкретное действие.',
    timing: 'Срабатывает один раз сразу после того, как карта разыграна и помещена на поле боя.',
  },
  {
    type: 'on_play_extra_charge', name: 'Заряд на следующий ход', icon: '▶',
    description: 'При розыгрыше карты в следующий ваш ход вы получите на 1 текущий заряд больше. Максимальное количество зарядов не увеличивается. Избыток заряда действует только один ход: например, 4/3, а на следующем ходу снова 4/4. При максимуме может быть 6/5, затем снова 5/5.',
    timing: 'Срабатывает один раз при розыгрыше карты; бонус применяется в начале вашего следующего хода.',
  },
  {
    type: 'grant_ally_shield', name: 'Щит союзнику', icon: '▶',
    description: 'При розыгрыше карты выберите союзную карту на поле. Выбранная карта получает Щит, который поглощает первый полученный урон.',
    timing: 'Срабатывает один раз при розыгрыше. Можно выбрать уже стоящую союзную карту или саму разыгрываемую карту.',
  },
  {
    type: 'summon', name: 'Призыв', icon: '▶',
    description: 'При розыгрыше этой карты на вашу сторону поля боя дополнительно призывается карта, ID которой задан администратором через /edit_card.',
    timing: 'Срабатывает один раз при розыгрыше. Призванная карта не запускает собственные эффекты «При розыгрыше».',
  },
  { type: 'discharge', name: 'Разряд', icon: '▶', description: 'В следующий ход противника его максимальное количество зарядов увеличится на 1 меньше обычного. Затем накопление зарядов продолжится как обычно.', timing: 'Срабатывает один раз при розыгрыше карты.' },
  { type: 'shield', name: 'Щит', icon: '🛡', description: 'Поглощает первый полученный картой урон — как от атаки противника, так и от ответного удара после собственной атаки.', timing: 'Действует, пока щит не поглотит первый урон. После этого щит ломается.' },
  { type: 'double_attack', name: 'Двойная атака', icon: '⚔', description: 'Позволяет этой карте атаковать дважды за один ход.', timing: 'Постоянный эффект: действует всё время, пока карта находится на поле боя.' },
  { type: 'speed', name: 'Скорость', icon: '💨', description: 'Карта может атаковать сразу после розыгрыша, не дожидаясь следующего хода.', timing: 'Постоянный эффект: отменяет ожидание одного хода после розыгрыша.' },
  { type: 'fear', name: 'Страх', icon: '😨', description: 'Все карты противника получают −1 к атаке, пока эта карта находится на поле боя. Эффекты нескольких источников Страха складываются.', timing: 'Постоянная аура: действует всё время, пока карта находится на поле боя.' },
  { type: 'poison', name: 'Яд', icon: '☠', description: 'Когда эта карта атакует карту противника, цель получает смертельный удар. Активный Щит поглощает попадание и снимается; Возрождение может спасти цель один раз.', timing: 'Постоянный эффект: действует при каждой атаке этой карты по другой карте.' },
  { type: 'inspiration', name: 'Воодушевление', icon: '✨', description: 'Пока эта карта находится на поле боя, все ваши карты, включая её саму, получают указанную прибавку к атаке или здоровью. Тип характеристики и величина бонуса настраиваются отдельно для каждой карты. Бонусы нескольких источников складываются.', timing: 'Постоянная аура: действует всё время, пока карта находится на поле боя.' },
  { type: 'on_play_burn', name: 'Ожог', icon: '🔥', description: 'При розыгрыше выберите карту противника. В начале двух следующих ходов её владельца она получает по 1 урону.', timing: 'Срабатывает один раз при розыгрыше. Длительность Ожога — 2 хода цели.' },
  { type: 'on_play_invulnerability', name: 'Неуязвимость', icon: '🟢', description: 'При розыгрыше карта получает защиту от любого урона до конца своего следующего хода.', timing: 'Активируется сразу при розыгрыше и действует весь текущий и следующий ваш ход.' },
  { type: 'on_play_copy', name: 'Копирование', icon: '🪞', description: 'При розыгрыше выберите любую карту на поле боя. Эта карта станет её копией: получит её изображение, характеристики и способности.', timing: 'Срабатывает один раз при розыгрыше. On-play эффекты скопированной карты повторно не запускаются.' },
  { type: 'rebirth', name: 'Возрождение', icon: '♻', description: 'После первого смертельного урона карта один раз возрождается с 1 здоровьем. После этого она может быть уничтожена обычным образом.', timing: 'Постоянный эффект с одним зарядом: доступен, пока карта не возродилась впервые.' },
  { type: 'on_play_steal', name: 'Кража карты', icon: '▶', description: 'При розыгрыше случайная карта из руки противника переходит в вашу руку.', timing: 'Срабатывает один раз сразу после розыгрыша. Если рука противника пуста, эффект ничего не меняет.' },
  { type: 'on_play_damage_hero', name: 'Урон герою 1', icon: '▶', description: 'При розыгрыше наносит 1 урон герою противника.', timing: 'Срабатывает один раз сразу после розыгрыша карты.' },
  { type: 'on_play_heal_hero', name: 'Лечение героя 1', icon: '▶', description: 'При розыгрыше восстанавливает вашему герою 1 здоровье, не выше максимального значения.', timing: 'Срабатывает один раз сразу после розыгрыша карты.' },
  { type: 'acrobat', name: 'Акробат', icon: '🤸', description: 'При каждом получении урона имеет 33% шанс полностью уклониться от него.', timing: 'Проверяется отдельно при каждом получении урона.' },
  { type: 'transformation', name: 'Трансформация', icon: '🔄', description: 'В начале каждого своего хода меняет местами атаку и текущее здоровье.', timing: 'Срабатывает в начале каждого вашего хода.' },
  { type: 'mercenary', name: 'Наёмник', icon: '🎯', description: 'Если эта карта уничтожает вражескую карту, получает +1 к атаке и +1 к здоровью.', timing: 'Срабатывает каждый раз, когда эта карта добивает другую карту.' },
  { type: 'venom', name: 'Веном', icon: '☠', description: 'В начале каждого вашего хода эта карта получает +2 к атаке. Бонусы накапливаются и сохраняются до конца боя.', timing: 'Срабатывает в начале каждого вашего хода, пока карта находится на поле.' },
  { type: 'regeneration', name: 'Регенерация', icon: '♻', description: 'В начале каждого вашего хода восстанавливает 1 здоровье, если оно ниже максимального. Здоровье не может стать выше максимального.', timing: 'Срабатывает в начале каждого вашего хода, пока карта находится на поле.' },
  { type: 'clockmaker', name: 'Часовщик', icon: '⏱️', description: 'Если эта карта входит в вашу колоду в начале матча, каждый ваш ход длится на 15 секунд дольше.', timing: 'Пассивная способность. Проверяется один раз в начале матча по полной колоде; последующее удаление карты не отменяет бонус.' },
  { type: 'area_damage', name: 'Урон по области', icon: '💥', description: 'При атаке по карте противника наносит такой же урон выбранной цели и картам непосредственно слева и справа от неё. Соседние карты не отвечают атакой.', timing: 'Постоянный эффект: срабатывает при каждой атаке этой карты по карте противника.' },
  { type: 'on_play_mind_control', name: 'Контроль разума', icon: '🧠', description: 'При розыгрыше выберите карту противника. Она пропустит свой следующий ход и не сможет атаковать в этот ход.', timing: 'Срабатывает один раз сразу после розыгрыша; выбранная карта пропускает ближайший следующий ход своего владельца.' },
  { type: 'on_play_soul_possession', name: 'Вселение души', icon: '👻', description: 'При розыгрыше выберите союзную карту. Она получает атаку и здоровье этой карты, а также её постоянные способности. Разыгранная карта не остаётся на поле.', timing: 'Срабатывает один раз при розыгрыше. Передаются характеристики и постоянные способности; другие эффекты при розыгрыше повторно не запускаются.' },
  { type: 'on_play_giant_slayer', name: 'Убийца великанов', icon: '🗡️', description: 'При розыгрыше мгновенно уничтожает случайную карту противника с наибольшей атакой.', timing: 'Срабатывает один раз при розыгрыше. При равной максимальной атаке цель выбирается случайно.' },
  { type: 'on_play_luck', name: 'Удача', icon: '🪙', description: 'При розыгрыше подбрасывает монету: с вероятностью 50% атака и здоровье карты удваиваются, а с вероятностью 50% делятся пополам с округлением вверх.', timing: 'Срабатывает один раз при розыгрыше. Результат определяется сервером и одинаков для обоих игроков.' },
  { type: 'shield_piercing', name: 'Пробитие щитов', icon: '💠', description: 'Атаки этой карты наносят урон здоровью вражеских карт, даже если на них действует Щит. Щит не поглощает такой удар.', timing: 'Постоянный эффект: действует при каждой атаке этой карты по вражеской карте. Не обходит Неуязвимость и уклонение Акробата.' },
  { type: 'hero_explosion', name: 'Взрыв', icon: '💣', description: 'За 2 заряда наносит 1 урон всем картам противника.', timing: 'Активная способность героя. Используется нажатием на кнопку над рамкой героя, один раз за ход.' },
  { type: 'hero_black_lanterns', name: 'Чёрные фонари', icon: '🖐', description: 'Все ваши карты при получении смертельного урона имеют 50% шанс возродиться с 1 здоровьем.', timing: 'Пассивная способность героя: действует постоянно и не требует зарядов.' },
  { type: 'hero_solar_energy', name: 'Энергия солнца', icon: '☀️', description: 'За 3 заряда все ваши карты на поле получают +1 к атаке и +1 к здоровью.', timing: 'Активная способность героя. Используется нажатием на кнопку над рамкой героя, один раз за ход.' },
  { type: 'hero_resistance', name: 'Сопротивление', icon: '🛡️', description: 'После смерти каждых 3 союзных карт призывает указанную через ID карту, если есть свободное место на поле.', timing: 'Пассивная способность героя. Счётчик смертей сохраняется на протяжении всего матча; каждая третья смерть запускает призыв.' },
  { type: 'hero_director', name: 'Директор', icon: '🎬', description: 'Потратьте 1 здоровье героя, чтобы взять одну карту из колоды. Используется один раз за ход. Нельзя использовать при 1 здоровье или при полной руке.', timing: 'Активная способность героя. Нажмите на кнопку над рамкой героя один раз за ход; расходуется здоровье, а не заряд.' },
  { type: 'hero_journalist', name: 'Журналист', icon: '🖋️', description: 'За 3 заряда меняет атаку и здоровье каждой карты на поле на случайные значения от 1 до 5.', timing: 'Активная способность героя. Все карты обоих игроков получают новые характеристики; здоровье становится одновременно текущим и максимальным. Один раз за ход.' },
];

const SORTED_ABILITY_DICTIONARY = [...ABILITY_DICTIONARY].sort((a, b) => a.name.localeCompare(b.name, 'ru'));

function getCardAbilityDescriptions(effects?: Array<{ type?: string; enabled?: boolean; description?: string; [key: string]: unknown }>) {
  if (!Array.isArray(effects)) return [];
  return effects
    .filter((effect) => effect && effect.enabled !== false && typeof effect.type === 'string')
    .map((effect) => {
      const type = String(effect.type).toLowerCase();
      const definition = ABILITY_DICTIONARY.find((item) => item.type === type);
      if (!definition && !effect.description) return null;
      const inspirationAmountRaw = Number(effect.amount ?? 1);
      const inspirationAmount = Number.isFinite(inspirationAmountRaw) ? Math.max(0, Math.min(99, Math.trunc(inspirationAmountRaw))) : 1;
      const inspirationStatRaw = String(effect.stat ?? 'attack').trim().toLowerCase();
      const inspirationStat = ['health', 'hp', 'здоровье', 'здоровья'].includes(inspirationStatRaw) ? 'health' : 'attack';
      const inspirationStatLabel = inspirationStat === 'health' ? 'здоровью' : 'атаке';
      const name = type === 'summon'
        ? `Призыв: ${String(effect.summon_card_title || (effect.card_id ? `карта #${effect.card_id}` : 'карта не настроена'))}`
        : type === 'inspiration'
          ? `+${inspirationAmount} к ${inspirationStatLabel}`
          : (definition?.name || String(effect.type));
      let badge = `${definition?.icon || '✦'} ${name.toLocaleUpperCase('ru-RU')}`;
      if (type === 'on_play_draw') badge = '▶ ВЗЯТЬ КАРТУ';
      else if (type === 'on_play_extra_charge') badge = '▶ +1 ЗАРЯД В СЛЕДУЮЩИЙ ХОД';
      else if (type === 'grant_ally_shield') badge = '▶ ЩИТ СОЮЗНИКУ';
      else if (type === 'on_play_burn') badge = '▶ ОЖОГ';
      else if (type === 'on_play_invulnerability') badge = '▶ НЕУЯЗВИМОСТЬ';
      else if (type === 'on_play_copy') badge = '▶ КОПИРОВАНИЕ';
      else if (type === 'on_play_steal') badge = '▶ КРАЖА КАРТЫ';
      else if (type === 'on_play_damage_hero') badge = '▶ УРОН ГЕРОЮ 1';
      else if (type === 'on_play_heal_hero') badge = '▶ ЛЕЧЕНИЕ ГЕРОЯ 1';
      else if (type === 'on_play_mind_control') badge = '▶ КОНТРОЛЬ РАЗУМА';
      else if (type === 'on_play_soul_possession') badge = '▶ ВСЕЛЕНИЕ ДУШИ';
      else if (type === 'on_play_giant_slayer') badge = '▶ УБИЙЦА ВЕЛИКАНОВ';
      else if (type === 'on_play_luck') badge = '▶ УДАЧА';
      else if (type === 'shield_piercing') badge = '💠 ПРОБИТИЕ ЩИТОВ';
      else if (type === 'clockmaker') badge = '⏱ ЧАСОВЩИК';
      else if (type === 'area_damage') badge = '💥 УРОН ПО ОБЛАСТИ';
      else if (type === 'inspiration') badge = '✨';
      else if (type === 'summon') badge = `▶ ПРИЗЫВ: ${String(effect.summon_card_title || (effect.card_id ? `#${effect.card_id}` : 'НЕ НАСТРОЕН')).toLocaleUpperCase('ru-RU')}`;
      const shortDescriptions: Record<string, string> = {
        defender: 'Противник может атаковать только карты с «Защитником», пока они есть на поле.',
        on_play_draw: 'Возьмите одну карту из колоды.',
        on_play_extra_charge: 'В начале следующего вашего хода получите +1 текущий заряд.',
        grant_ally_shield: 'Выберите союзную карту: она получит Щит.',
        summon: 'При розыгрыше призывает дополнительную карту.',
        discharge: 'В следующий ход противника его максимум зарядов увеличится на 1 меньше.',
        shield: 'Полностью поглощает первый полученный урон.',
        double_attack: 'Может атаковать дважды за ход.',
        speed: 'Может атаковать сразу после розыгрыша.',
        on_play_burn: 'Выберите карту противника: в начале двух следующих ходов она получит по 1 урону.',
        on_play_invulnerability: 'Не получает никакого урона до конца своего следующего хода.',
        on_play_copy: 'Выберите карту на поле: эта карта станет её копией.',
        rebirth: 'После первого уничтожения один раз возрождается с 1 здоровьем.',
        on_play_steal: 'Случайная карта из руки противника переходит в вашу руку.',
        on_play_damage_hero: 'Наносит 1 урон герою противника.',
        on_play_heal_hero: 'Восстанавливает вашему герою 1 здоровье, не выше максимума.',
        acrobat: 'Имеет 33% шанс уклониться от каждого получаемого урона.',
        transformation: 'В начале вашего хода меняет местами атаку и здоровье.',
        mercenary: 'Уничтожив карту противника, получает +1 к атаке и здоровью.',
        venom: 'В начале вашего хода получает +2 к атаке. Бонусы накапливаются.',
        regeneration: 'В начале вашего хода восстанавливает 1 здоровье.',
        clockmaker: 'Если эта карта была в вашей колоде в начале матча, ваши ходы длятся на 15 секунд дольше.',
        area_damage: 'При атаке по карте наносит такой же урон соседним картам слева и справа от цели.',
        on_play_mind_control: 'Выберите карту противника: она пропустит следующий ход и не сможет атаковать.',
        on_play_soul_possession: 'Выберите союзную карту: она получит атаку, здоровье и постоянные способности этой карты. Сама карта исчезнет после вселения.',
        on_play_giant_slayer: 'При розыгрыше уничтожает карту противника с наибольшей атакой. При равенстве цель выбирается случайно.',
        on_play_luck: 'При розыгрыше бросает монету: 50% — атака и здоровье удваиваются, 50% — делятся пополам с округлением вверх.',
        shield_piercing: 'Атаки этой карты проходят сквозь Щит и наносят урон здоровью. Не обходит Неуязвимость и уклонение Акробата.',
        hero_explosion: 'За 2 заряда наносит 1 урон всем картам противника.',
        hero_black_lanterns: 'Ваши карты имеют 50% шанс возродиться с 1 здоровьем после смертельного урона.',
        hero_solar_energy: 'За 3 заряда ваши карты получают +1 к атаке и +1 к здоровью.',
        hero_resistance: 'После смерти каждых 3 союзных карт призывает указанную карту, если есть свободное место.',
        hero_director: 'Потратьте 1 здоровье героя, чтобы взять одну карту. Один раз за ход; при 1 здоровье и полной руке недоступно.',
        hero_journalist: 'За 3 заряда каждая карта на поле получает случайные атаку и здоровье от 1 до 5.',
        fear: 'Карты противника получают −1 к атаке, пока источник Страха находится на поле.',
        poison: 'При атаке по карте противника наносит смертельный удар. Щит поглощает попадание.',
        inspiration: `Пока эта карта на поле, ваши карты получают +${inspirationAmount} к ${inspirationStatLabel}. Бонусы складываются.`,
      };
      return {
        type,
        name: type === 'on_play_draw' ? 'Возьмите карту' : name,
        icon: definition?.icon || '✦',
        description: type === 'hero_resistance'
          ? 'После смерти каждых 3 союзных карт призывает Batman "Injustice", если есть свободное место на поле.'
          : shortDescriptions[type] || String(effect.description || definition?.description || ''),
        badge,
      };
    })
    .filter((item): item is { type: string; name: string; icon: string; description: string; badge: string } => item !== null);
}

// Compact labels for persistent battlefield abilities. On-play abilities stay in the detailed card view only.
function getBattlefieldPassiveAbilityLabels(card: BattleCard) {
  const permanentTypes = new Set([
    'defender', 'double_attack', 'speed', 'fear', 'poison', 'inspiration',
    'rebirth', 'acrobat', 'transformation', 'mercenary', 'venom', 'regeneration', 'shield', 'clockmaker', 'area_damage', 'shield_piercing',
  ]);
  const seen = new Set<string>();
  const labels = getCardAbilityDescriptions(card.effects)
    .filter((ability) => permanentTypes.has(ability.type))
    .filter((ability) => {
      if (seen.has(ability.type)) return false;
      if (ability.type === 'rebirth' && !card.rebirth_available) return false;
      if (ability.type === 'shield' && !card.shield_active) return false;
      seen.add(ability.type);
      return true;
    })
    .map((ability) => ({
      type: ability.type,
      icon: ability.icon,
      name: ability.type === 'inspiration' ? `Воодушевление ${ability.name}` : ability.name,
    }));

  // A granted Shield is a live battlefield status even if the card has no native shield effect.
  if (card.shield_active && !seen.has('shield')) {
    labels.push({ type: 'shield', icon: '🛡', name: 'Щит' });
  }
  return labels;
}

// Warm the browser cache for the opening hand before the battlefield is shown.
// A small concurrency limit avoids flooding the API/Telegram source on match start.
function preloadBattleImages(urls: string[]) {
  const uniqueUrls = Array.from(new Set(urls.filter(Boolean)));
  let nextIndex = 0;
  const worker = async () => {
    while (nextIndex < uniqueUrls.length) {
      const url = uniqueUrls[nextIndex++];
      for (let attempt = 0; attempt < 3; attempt += 1) {
        const loaded = await new Promise<boolean>((resolve) => {
          const image = new Image();
          image.decoding = 'async';
          image.onload = () => resolve(true);
          image.onerror = () => resolve(false);
          image.src = attempt === 0 ? url : `${url}${url.includes('?') ? '&' : '?'}image_retry=${attempt}`;
        });
        if (loaded) break;
        if (attempt < 2) await new Promise((resolve) => window.setTimeout(resolve, 250 * (attempt + 1)));
      }
    }
  };
  void Promise.all(Array.from({ length: Math.min(3, uniqueUrls.length) }, () => worker()));
}

type CardMediaProps = {
  src: string;
  mediaType?: string;
  alt?: string;
  draggable?: boolean;
  className?: string;
};

function isVideoCardMedia(src: string, mediaType?: string): boolean {
  const cleanUrl = src.split(/[?#]/, 1)[0].toLowerCase();
  if (cleanUrl.endsWith(".gif")) return false;
  if (/\.(mp4|webm|mov|m4v)$/.test(cleanUrl)) return true;
  return ["animation", "video"].includes((mediaType || "").toLowerCase());
}

function CardMedia({ src, mediaType, alt = "", draggable = false, className }: CardMediaProps) {
  if (isVideoCardMedia(src, mediaType)) {
    return <video className={className} src={src} autoPlay muted loop playsInline preload="metadata" draggable={draggable} aria-label={alt || undefined} />;
  }
  return <img className={className} src={src} alt={alt} draggable={draggable} />;
}

export default function App() {
  const [screen, setScreen] = useState<ScreenState>({ status: 'loading' });
  const [initData, setInitData] = useState('');
  const [view, setView] = useState<'home' | 'collection' | 'hero' | 'dictionary' | 'battle' | 'spectator-list'>('home');
  const [cards, setCards] = useState<Card[]>([]);
  const [heroCards, setHeroCards] = useState<Card[]>([]);
  const [selectedHeroId, setSelectedHeroId] = useState<number | null>(null);
  const [heroLoading, setHeroLoading] = useState(false);
  const [heroError, setHeroError] = useState('');
  const [heroSaving, setHeroSaving] = useState(false);
  const [heroPage, setHeroPage] = useState(0);
  const [dictionaryPage, setDictionaryPage] = useState(0);
  const [heroNotice, setHeroNotice] = useState('');
  const [collectionLoading, setCollectionLoading] = useState(false);
  const [collectionError, setCollectionError] = useState('');
  const [page, setPage] = useState(0);
  const [sortMode, setSortMode] = useState<'id' | 'rarity-asc' | 'rarity-desc' | 'cost-asc' | 'cost-desc'>('id');
  const [sortModalOpen, setSortModalOpen] = useState(false);
  const [rarityFilter, setRarityFilter] = useState('Все редкости');
  const [costFilter, setCostFilter] = useState('all');
  const [onlyDeckEligible, setOnlyDeckEligible] = useState(false);
  const [selectedCard, setSelectedCard] = useState<Card | null>(null);
  const [deckIds, setDeckIds] = useState<number[]>([]);
  const [savedDeckIds, setSavedDeckIds] = useState<number[] | null>(null);
  const [deckSaving, setDeckSaving] = useState(false);
  const [deckNotice, setDeckNotice] = useState('');
  const [deckAlert, setDeckAlert] = useState<string[]>([]);
  const [deckMessage, setDeckMessage] = useState('');
  const [onlineCount, setOnlineCount] = useState(0);
  const [searchOpen, setSearchOpen] = useState(false);
  const [matchStatus, setMatchStatus] = useState<'idle' | 'searching' | 'matched'>('idle');
  const [opponentName, setOpponentName] = useState('');
  const [searchSeconds, setSearchSeconds] = useState(0);
  const [matchError, setMatchError] = useState('');
  const [battleInfo, setBattleInfo] = useState<BattleInfo | null>(null);
  const [spectatorMatches, setSpectatorMatches] = useState<SpectatorMatch[]>([]);
  const [spectatorPage, setSpectatorPage] = useState(0);
  const [spectatorLoading, setSpectatorLoading] = useState(false);
  const [spectatorError, setSpectatorError] = useState('');
  const [spectatorFinished, setSpectatorFinished] = useState(false);
  const [previewCard, setPreviewCard] = useState<BattleCard | null>(null);
  const [inspectedHeroAbility, setInspectedHeroAbility] = useState<AbilityInspection | null>(null);
  const heroAbilityInspectTimerRef = useRef<number | null>(null);
  const heroAbilityInspectTriggeredRef = useRef(false);
  const [draggingCardId, setDraggingCardId] = useState<number | null>(null);
  const [draggingHandKey, setDraggingHandKey] = useState<string | null>(null);
  const [dragPosition, setDragPosition] = useState<{ x: number; y: number } | null>(null);
  const [playingCard, setPlayingCard] = useState(false);
  const [pendingPlay, setPendingPlay] = useState<PendingBattlePlay | null>(null);
  const [grantedShieldUnitIds, setGrantedShieldUnitIds] = useState<string[]>([]);
  const [brokenShieldUnitIds, setBrokenShieldUnitIds] = useState<string[]>([]);
  const [summonedUnitIds, setSummonedUnitIds] = useState<string[]>([]);
  const [attackingUnitId, setAttackingUnitId] = useState<string | null>(null);
  const [attackTarget, setAttackTarget] = useState<{ type: 'card' | 'hero'; id?: number; unitId?: string } | null>(null);
  const [attackAnimating, setAttackAnimating] = useState(false);
  const [attackFlight, setAttackFlight] = useState<{ card: BattleCard; x: number; y: number; dx: number; dy: number; event_id?: number } | null>(null);
  const [heroAbilityDragging, setHeroAbilityDragging] = useState(false);
  const [heroAbilityDragPosition, setHeroAbilityDragPosition] = useState<{ x: number; y: number } | null>(null);
  const [heroAbilityTarget, setHeroAbilityTarget] = useState<{ type: 'card' | 'hero'; id?: number; unitId?: string } | null>(null);
  const [heroAbilitySubmitting, setHeroAbilitySubmitting] = useState(false);
  const [heroAbilityImpact, setHeroAbilityImpact] = useState<{ event_id: number; target_type: 'card' | 'hero' | 'none'; target_side: 'player' | 'opponent'; target_unit_id?: string | null } | null>(null);
  const [heroBombAnimation, setHeroBombAnimation] = useState<{ event_id: number; source_side: 'player' | 'opponent' } | null>(null);
  const [solarEnergyAnimation, setSolarEnergyAnimation] = useState<{ event_id: number; unit_ids: string[] } | null>(null);
  const [journalistAnimation, setJournalistAnimation] = useState<{ event_id: number; unit_ids: string[]; source_side: 'player' | 'opponent' } | null>(null);
  const [clockmakerRevealAnimation, setClockmakerRevealAnimation] = useState<{ event_id: number; cards: NonNullable<BattleInfo['clockmaker_reveal']>['cards'] } | null>(null);
  const [mindControlPendulum, setMindControlPendulum] = useState<{ event_id: number; target_side: 'player' | 'opponent'; target_unit_id: string } | null>(null);
  const [soulPossessionAnimation, setSoulPossessionAnimation] = useState<NonNullable<BattleInfo['last_soul_possession']> | null>(null);
  const [giantSlayerAnimation, setGiantSlayerAnimation] = useState<NonNullable<BattleInfo['last_giant_slayer']> | null>(null);
  const [luckAnimation, setLuckAnimation] = useState<NonNullable<BattleInfo['last_luck']> | null>(null);
  const [destroyedCards, setDestroyedCards] = useState<Array<{ card: BattleCard; side: 'player' | 'opponent'; unitId: string }>>([]);
  const [gameResult, setGameResult] = useState<'win' | 'loss' | null>(null);
  const resultTimerStartedRef = useRef(false);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [isDesktopClient, setIsDesktopClient] = useState(() => typeof window !== 'undefined' && window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 700px)').matches);
  const [landscapeGateVisible, setLandscapeGateVisible] = useState(false);
  const [landscapeGateMessage, setLandscapeGateMessage] = useState('Поверните устройство горизонтально, чтобы продолжить.');
  const [firstTurnNotice, setFirstTurnNotice] = useState('');
  const [turnSubmitting, setTurnSubmitting] = useState(false);
  const [turnSeconds, setTurnSeconds] = useState(60);
  const [drawnHandKeys, setDrawnHandKeys] = useState<string[]>([]);
  const [burnedCard, setBurnedCard] = useState<BattleCard | null>(null);
  const [fatigueDamage, setFatigueDamage] = useState<{ damage: number; event_id: number } | null>(null);
  const [dischargeAnimation, setDischargeAnimation] = useState<{ event_id: number } | null>(null);
  const [playerHeroEffect, setPlayerHeroEffect] = useState<{ event_id: number; effect: 'damage' | 'heal'; amount: number } | null>(null);
  const [opponentHeroEffect, setOpponentHeroEffect] = useState<{ event_id: number; effect: 'damage' | 'heal'; amount: number } | null>(null);
  const [acrobatCards, setAcrobatCards] = useState<string[]>([]);
  const [mercenaryCards, setMercenaryCards] = useState<string[]>([]);
  const [transformedCards, setTransformedCards] = useState<string[]>([]);
  const combatEffectEventRef = useRef<number | null>(null);
  const transformEventsRef = useRef<Record<string, number>>({});
  const dischargeEventRef = useRef<number | null>(null);
  const summonEventRef = useRef<number | null>(null);
  const resistanceSummonEventRef = useRef<number | null>(null);
  const allyShieldEventRef = useRef<number | null>(null);
  const clockmakerRevealEventRef = useRef<number | null>(null);
  const mindControlEventRef = useRef<number | null>(null);
  const soulPossessionEventRef = useRef<number | null>(null);
  const giantSlayerEventRef = useRef<number | null>(null);
  const luckEventRef = useRef<number | null>(null);
  const heroEffectEventsRef = useRef<number[]>([]);
  const fatigueEventRef = useRef<number | null>(null);
  const handPointerRef = useRef<{ pointerId: number; card: BattleCard; handKey: string; x: number; y: number; canPlay: boolean } | null>(null);
  const fieldCardPointerRef = useRef<{ pointerId: number; card: BattleCard; x: number; y: number; canAttack: boolean; unitId?: string; pointerType: string } | null>(null);
  const heroAbilityPointerRef = useRef<{ pointerId: number } | null>(null);
  const heroAbilityEventRef = useRef<number | null>(null);
  // On desktop, inspection is hover-only. Suppress it from mouse-down until mouse-up
  // so dragging an attacker over enemy cards never opens a modal over the target.
  const suppressBattleHoverPreviewRef = useRef(false);
  const handPressTimerRef = useRef<number | null>(null);
  const fieldPressTimerRef = useRef<number | null>(null);
  const burnedEventRef = useRef<number | null>(null);
  const [chargesPulsing, setChargesPulsing] = useState(false);
  const previousBattleRef = useRef<BattleInfo | null>(null);
  const lastAttackEventRef = useRef<number | null>(null);
  const timeoutTriggeredRef = useRef(false);
  const battleScreenRef = useRef<HTMLElement | null>(null);
  const playerBattleLaneRef = useRef<HTMLDivElement | null>(null);
  const preloadedBattleImagesRef = useRef('');
  const readyLobbyRef = useRef('');
  const searchStartedAt = useRef<number | null>(null);
  const matchPollRef = useRef<number | null>(null);
  // Prevent stale matchmaking snapshots from overwriting a newer battle action.
  // Poll requests are single-flight, and any poll started before a mutation is discarded.
  const battleSnapshotEpochRef = useRef(0);
  const battleMutationsInFlightRef = useRef(0);
  const lastAppliedBattleMutationRef = useRef(0);
  const beginBattleMutation = () => {
    battleMutationsInFlightRef.current += 1;
    battleSnapshotEpochRef.current += 1;
    return battleSnapshotEpochRef.current;
  };
  const applyBattleMutationSnapshot = (token: number, nextBattle: BattleInfo | null | undefined) => {
    if (nextBattle && token >= lastAppliedBattleMutationRef.current) {
      lastAppliedBattleMutationRef.current = token;
      setBattleInfo(nextBattle);
    }
  };
  const finishBattleMutation = () => {
    battleMutationsInFlightRef.current = Math.max(0, battleMutationsInFlightRef.current - 1);
    // Invalidate every snapshot request that may have overlapped this mutation.
    battleSnapshotEpochRef.current += 1;
  };

  useEffect(() => () => {
    if (handPressTimerRef.current !== null) window.clearTimeout(handPressTimerRef.current);
    if (fieldPressTimerRef.current !== null) window.clearTimeout(fieldPressTimerRef.current);
  }, []);

  useEffect(() => {
    const telegram = window.Telegram?.WebApp;
    if (!telegram?.initData) {
      setScreen({ status: 'error', message: 'Открой игру через Telegram-бота, чтобы мы могли проверить твой аккаунт.' });
      return;
    }
    telegram.ready();
    telegram.expand();
    setInitData(telegram.initData);
    let cancelled = false;
    fetch('/api/auth/telegram', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ init_data: telegram.initData }),
    })
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail || 'Не удалось выполнить авторизацию.');
        return body as AuthResponse;
      })
      .then((body) => { if (!cancelled) setScreen({ status: 'ready', player: body.player }); })
      .catch((error: unknown) => {
        const message = error instanceof Error ? error.message : 'Неизвестная ошибка авторизации.';
        if (!cancelled) setScreen({ status: 'error', message });
      });
    return () => { cancelled = true; };
  }, []);

  const openCollection = async () => {
    setView('collection');
    setCollectionLoading(true);
    setCollectionError('');
    try {
      const response = await fetch('/api/collection', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ init_data: initData }),
      });
      const responseText = await response.text();
      let body: { detail?: string; cards?: Card[]; deck_ids?: number[] };
      try {
        body = JSON.parse(responseText) as { detail?: string; cards?: Card[]; deck_ids?: number[] };
      } catch {
        throw new Error(`Сервер вернул не JSON (HTTP ${response.status}). Проверьте логи backend.`);
      }
      if (!response.ok) throw new Error(body.detail || `Не удалось загрузить коллекцию (HTTP ${response.status}).`);
      setCards(Array.isArray(body.cards) ? body.cards : []);
      const loadedDeck = Array.isArray(body.deck_ids) ? body.deck_ids : [];
      setDeckIds(loadedDeck);
      setSavedDeckIds(loadedDeck);
      setDeckNotice('');
      setDeckAlert([]);
      setDeckMessage('');
      setPage(0);
    } catch (error) {
      setCollectionError(error instanceof Error ? error.message : 'Ошибка загрузки коллекции.');
    } finally {
      setCollectionLoading(false);
    }
  };

  const openHero = async () => {
    setView('hero');
    setHeroLoading(true);
    setHeroError('');
    setHeroNotice('');
    try {
      const response = await fetch('/api/hero', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ init_data: initData }),
      });
      const body = await response.json() as { detail?: string; cards?: Card[]; selected_hero_id?: number | null };
      if (!response.ok) throw new Error(body.detail || 'Не удалось загрузить героев.');
      setHeroCards(Array.isArray(body.cards) ? body.cards : []);
      setHeroPage(0);
      setSelectedHeroId(typeof body.selected_hero_id === 'number' ? body.selected_hero_id : null);
    } catch (error) {
      setHeroError(error instanceof Error ? error.message : 'Ошибка загрузки героев.');
    } finally { setHeroLoading(false); }
  };

  const chooseHero = async (cardId: number | null) => {
    if (heroSaving) return;
    setHeroSaving(true); setHeroNotice(''); setHeroError('');
    try {
      const response = await fetch('/api/hero/select', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ init_data: initData, card_id: cardId }),
      });
      const body = await response.json() as { detail?: string; message?: string; selected_hero_id?: number | null };
      if (!response.ok) throw new Error(body.detail || 'Не удалось сохранить героя.');
      setSelectedHeroId(typeof body.selected_hero_id === 'number' ? body.selected_hero_id : null);
      setHeroNotice(body.message || 'Выбор героя сохранён.');
    } catch (error) {
      setHeroError(error instanceof Error ? error.message : 'Ошибка сохранения героя.');
    } finally { setHeroSaving(false); }
  };

  const postMatchmaking = async (path: string, extra: Record<string, number | string> = {}) => {
    const response = await fetch(path, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ init_data: initData, ...extra }),
    });
    const body = await response.json() as { detail?: string | { message?: string; missing_cards?: string[] }; status?: string; opponent_name?: string; online_count?: number; winner_id?: string | null; battle?: BattleInfo; matches?: SpectatorMatch[]; finished?: boolean };
    if (!response.ok) {
      const detail = body.detail;
      const error = new Error(typeof detail === 'string' ? detail : detail?.message || 'Ошибка запроса к серверу.') as Error & { missingCards?: string[] };
      if (detail && typeof detail === 'object' && Array.isArray(detail.missing_cards)) error.missingCards = detail.missing_cards;
      throw error;
    }
    return body;
  };

  const refreshSpectatorMatches = async () => {
    setSpectatorLoading(true);
    setSpectatorError('');
    try {
      const body = await postMatchmaking('/api/spectator/active');
      const nextMatches = Array.isArray(body.matches) ? body.matches : [];
      setSpectatorMatches(nextMatches);
      setSpectatorPage((current) => Math.min(current, Math.max(0, Math.ceil(nextMatches.length / 6) - 1)));
    } catch (error) {
      setSpectatorError(error instanceof Error ? error.message : 'Не удалось загрузить матчи.');
    } finally {
      setSpectatorLoading(false);
    }
  };

  const openSpectatorList = async () => {
    setView('spectator-list');
    await refreshSpectatorMatches();
  };

  const watchSpectatorMatch = async (lobbyId: string) => {
    setSpectatorError('');
    setSpectatorFinished(false);
    try {
      const body = await postMatchmaking('/api/spectator/watch', { lobby_id: lobbyId });
      if (body.finished || !body.battle) throw new Error('Этот матч уже завершился. Обновите список матчей.');
      previousBattleRef.current = null;
      lastAttackEventRef.current = null;
      combatEffectEventRef.current = null;
      setGameResult(null);
      setBattleInfo(body.battle);
      setView('battle');
    } catch (error) {
      const message = error instanceof Error ? error.message : 'Не удалось подключиться к матчу.';
      await refreshSpectatorMatches();
      setSpectatorError(message);
    }
  };

  const leaveSpectator = () => {
    setBattleInfo(null);
    setSpectatorFinished(false);
    setPreviewCard(null);
    previousBattleRef.current = null;
    setView('spectator-list');
    void refreshSpectatorMatches();
  };

  const deckCountFor = (cardId: number) => deckIds.filter((id) => id === cardId).length;

  const addCardToDeck = (card: Card) => {
    const currentCount = deckCountFor(card.id);
    if (deckIds.length >= 15 || currentCount >= 1 || !card.stats_available || card.unavailable || card.rarity.toLowerCase() === 'highlight') return;
    setDeckIds((current) => [...current, card.id]);
    setDeckNotice('');
    setDeckAlert([]);
    setDeckMessage('');
  };

  const removeDeckCard = (index: number) => {
    setDeckIds((current) => current.filter((_, itemIndex) => itemIndex !== index));
    setDeckNotice('');
  };

  const saveDeck = async () => {
    if (deckIds.length !== 15 || deckSaving) return;
    setDeckSaving(true); setDeckNotice(''); setDeckAlert([]); setDeckMessage('');
    try {
      const response = await fetch('/api/deck/save', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ init_data: initData, card_ids: deckIds }),
      });
      const body = await response.json() as { detail?: string | { message?: string; missing_cards?: string[] }; message?: string };
      if (!response.ok) {
        const detail = body.detail;
        if (detail && typeof detail === 'object' && Array.isArray(detail.missing_cards)) {
          setDeckAlert(detail.missing_cards);
          return;
        }
        throw new Error(typeof detail === 'string' ? detail : detail?.message || 'Не удалось сохранить колоду.');
      }
      setSavedDeckIds([...deckIds]);
      setDeckNotice(body.message || 'Колода сохранена.');
    } catch (error) {
      setDeckNotice(error instanceof Error ? error.message : 'Ошибка сохранения колоды.');
    } finally { setDeckSaving(false); }
  };

  const startGameSearch = async () => {
    setMatchError(''); setOpponentName(''); setSearchSeconds(0);
    if (savedDeckIds !== null && (savedDeckIds.length !== deckIds.length || savedDeckIds.some((id, index) => id !== deckIds[index]))) {
      setDeckMessage('В колоде есть несохранённые изменения. Вернитесь в раздел «Коллекция» и сохраните колоду перед поиском матча.');
      return;
    }
    try {
      const body = await postMatchmaking('/api/matchmaking/search');
      searchStartedAt.current = Date.now();
      setSearchOpen(true); setMatchStatus(body.status === 'matched' ? 'matched' : 'searching');
      if (body.status === 'matched') {
        setOpponentName(body.opponent_name || 'Игрок');
        if (body.battle) setBattleInfo(body.battle);
      }
    } catch (error) {
      const typed = error as Error & { missingCards?: string[] };
      if (typed.missingCards?.length) setDeckAlert(typed.missingCards);
      else setDeckMessage(typed.message || 'Не удалось начать поиск.');
    }
  };

  const cancelGameSearch = async () => {
    if (matchPollRef.current !== null) window.clearInterval(matchPollRef.current);
    matchPollRef.current = null;
    try { await postMatchmaking('/api/matchmaking/cancel'); } catch { /* closing the dialog is still allowed */ }
    setSearchOpen(false); setMatchStatus('idle'); setMatchError('');
  };

  const endBattleTurn = async (timedOut = false) => {
    if (!battleInfo || battleInfo.is_spectator || (!battleInfo.is_my_turn && !timedOut) || turnSubmitting) return;
    setTurnSubmitting(true);
    const mutationToken = beginBattleMutation();
    try {
      const body = await postMatchmaking('/api/matchmaking/end-turn');
      applyBattleMutationSnapshot(mutationToken, body.battle);
      timeoutTriggeredRef.current = false;
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Не удалось передать ход.');
    } finally { finishBattleMutation(); setTurnSubmitting(false); }
  };

  const submitBattleCard = async (cardId: number, insertIndex: number, targetUnitId?: string, targetEnemyUnitId?: string, copyTargetUnitId?: string, copyTargetSide?: 'ally' | 'enemy', mindControlTargetUnitId?: string, soulPossessionTargetUnitId?: string) => {
    if (!battleInfo || battleInfo.is_spectator || !battleInfo.game_started || !battleInfo.is_my_turn || playingCard) return;
    const card = battleInfo.hand.find((item) => item.id === cardId);
    if (!card) return;
    const hasSummon = card.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === 'summon') || false;
    const hasSoulPossession = card.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === 'on_play_soul_possession') || false;
    const requiredSlots = hasSoulPossession ? (hasSummon ? 1 : 0) : (hasSummon ? 2 : 1);
    if (battleInfo.played_cards.length + requiredSlots > 5) {
      setMatchError(hasSummon && !hasSoulPossession ? 'Для розыгрыша карты с призывом нужно два свободных места на поле.' : 'На вашей стороне уже находятся 5 карт.');
      return;
    }
    if (battleInfo.charges < card.value) return;
    setPlayingCard(true);
    setPreviewCard(null);
    setMatchError('');
    const mutationToken = beginBattleMutation();
    try {
      const body = await postMatchmaking('/api/matchmaking/play-card', {
        card_id: cardId,
        insert_index: insertIndex,
        ...(targetUnitId ? { target_unit_id: targetUnitId } : {}),
        ...(targetEnemyUnitId ? { target_enemy_unit_id: targetEnemyUnitId } : {}),
        ...(mindControlTargetUnitId ? { mind_control_target_unit_id: mindControlTargetUnitId } : {}),
        ...(soulPossessionTargetUnitId ? { soul_possession_target_unit_id: soulPossessionTargetUnitId } : {}),
        ...(copyTargetUnitId && copyTargetSide ? { copy_target_unit_id: copyTargetUnitId, copy_target_side: copyTargetSide } : {}),
      });
      applyBattleMutationSnapshot(mutationToken, body.battle);
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Не удалось разыграть карту.');
    } finally {
      finishBattleMutation();
      setPlayingCard(false);
      setPendingPlay(null);
      setDraggingCardId(null); setDraggingHandKey(null);
      setDragPosition(null);
    }
  };

  const playCardOnBoard = async (cardId: number, insertIndex: number, targetUnitId?: string) => {
    if (!battleInfo || !battleInfo.game_started || !battleInfo.is_my_turn || playingCard) { setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null); return; }
    const card = battleInfo.hand.find((item) => item.id === cardId);
    if (!card || battleInfo.charges < card.value) { setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null); return; }
    const hasEffect = (type: string) => card.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === type) || false;
    const needsAllyTarget = hasEffect('grant_ally_shield');
    const needsEnemyTarget = hasEffect('on_play_burn') && battleInfo.opponent_played_cards.length > 0;
    const needsMindControlTarget = hasEffect('on_play_mind_control') && battleInfo.opponent_played_cards.length > 0;
    const needsSoulPossessionTarget = hasEffect('on_play_soul_possession');
    const needsCopyTarget = hasEffect('on_play_copy');
    if (needsSoulPossessionTarget && battleInfo.played_cards.length === 0) {
      setMatchError('Для «Вселения души» нужна хотя бы одна союзная карта на поле.');
      setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null);
      return;
    }
    if (needsCopyTarget && battleInfo.played_cards.length + battleInfo.opponent_played_cards.length === 0) {
      setMatchError('Для копирования на поле должна находиться хотя бы одна другая карта.');
      setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null);
      return;
    }
    setPreviewCard(null);
    setDraggingCardId(null); setDraggingHandKey(null);
    setDragPosition(null);
    const targetKind = needsAllyTarget && !targetUnitId ? 'ally' : needsEnemyTarget ? 'enemy' : needsMindControlTarget ? 'mind_control' : needsSoulPossessionTarget ? 'soul_possession' : needsCopyTarget ? 'copy' : null;
    if (targetKind) {
      setPendingPlay({ cardId, insertIndex, targetKind, allyTargetUnitId: targetUnitId });
      return;
    }
    await submitBattleCard(cardId, insertIndex, targetUnitId);
  };

  const choosePendingTarget = (targetUnitId: string, copySide?: 'ally' | 'enemy') => {
    if (!pendingPlay || !battleInfo) return;
    const pending = pendingPlay;
    const picked = {
      ...pending,
      ...(pending.targetKind === 'ally' ? { allyTargetUnitId: targetUnitId } : {}),
      ...(pending.targetKind === 'enemy' ? { enemyTargetUnitId: targetUnitId } : {}),
      ...(pending.targetKind === 'mind_control' ? { mindControlTargetUnitId: targetUnitId } : {}),
      ...(pending.targetKind === 'soul_possession' ? { soulPossessionTargetUnitId: targetUnitId } : {}),
      ...(pending.targetKind === 'copy' ? { copyTargetUnitId: targetUnitId, copyTargetSide: copySide } : {}),
    };
    const card = battleInfo.hand.find((item) => item.id === pending.cardId);
    const hasEffect = (type: string) => card?.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === type) || false;
    let nextTarget: PendingBattlePlay['targetKind'] | null = null;
    if (hasEffect('grant_ally_shield') && !picked.allyTargetUnitId) nextTarget = 'ally';
    else if (hasEffect('on_play_burn') && battleInfo.opponent_played_cards.length > 0 && !picked.enemyTargetUnitId) nextTarget = 'enemy';
    else if (hasEffect('on_play_mind_control') && battleInfo.opponent_played_cards.length > 0 && !picked.mindControlTargetUnitId) nextTarget = 'mind_control';
    else if (hasEffect('on_play_soul_possession') && !picked.soulPossessionTargetUnitId) nextTarget = 'soul_possession';
    else if (hasEffect('on_play_copy') && !picked.copyTargetUnitId) nextTarget = 'copy';

    if (nextTarget) {
      setPendingPlay({ ...picked, targetKind: nextTarget });
      return;
    }
    setPendingPlay(null);
    void submitBattleCard(
      pending.cardId,
      pending.insertIndex,
      picked.allyTargetUnitId,
      picked.enemyTargetUnitId,
      picked.copyTargetUnitId,
      picked.copyTargetSide,
      picked.mindControlTargetUnitId,
      picked.soulPossessionTargetUnitId,
    );
  };

  const submitAttack = async (target: { type: 'card' | 'hero'; id?: number; unitId?: string }) => {
    if (!battleInfo || battleInfo.is_spectator || attackingUnitId === null || attackAnimating) return;
    const attackerCard = battleInfo.played_cards.find((item) => item.unit_instance_id === attackingUnitId);
    if (!attackerCard) return;
    setAttackAnimating(true);
    const mutationToken = beginBattleMutation();
    try {
      const body = await postMatchmaking('/api/matchmaking/attack', {
        attacker_card_id: attackerCard.id,
        attacker_unit_id: attackingUnitId,
        target_type: target.type,
        ...(target.id ? { target_card_id: target.id } : {}),
        ...(target.unitId ? { target_unit_id: target.unitId } : {}),
      });
      applyBattleMutationSnapshot(mutationToken, body.battle);
      if (body.winner_id) {
        const winnerId = body.winner_id;
        setBattleInfo((current) => current ? ({ ...current, ...(body.winner_id === screenPlayerIdRef.current ? { opponent: { ...current.opponent, health: 0 } } : { player: { ...current.player, health: 0 } }) }) : current);
        if (!resultTimerStartedRef.current) { resultTimerStartedRef.current = true; window.setTimeout(() => setGameResult(winnerId === screenPlayerIdRef.current ? 'win' : 'loss'), 2850); }
      }
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Не удалось атаковать цель.');
    } finally {
      finishBattleMutation();
      setAttackingUnitId(null); setAttackTarget(null); setDragPosition(null);
      window.setTimeout(() => setAttackAnimating(false), 350);
    }
  };

  const submitDefaultHeroAbility = async (target: { type: 'card' | 'hero'; id?: number; unitId?: string }) => {
    if (!battleInfo || battleInfo.is_spectator || !battleInfo.is_my_turn || !battleInfo.player.hero_ability?.can_use || heroAbilitySubmitting) return;
    setHeroAbilitySubmitting(true);
    const mutationToken = beginBattleMutation();
    try {
      const body = await postMatchmaking('/api/matchmaking/hero-ability', {
        ability_id: 'dc_pd_shot',
        target_type: target.type,
        ...(target.id ? { target_card_id: target.id } : {}),
        ...(target.unitId ? { target_unit_id: target.unitId } : {}),
      });
      applyBattleMutationSnapshot(mutationToken, body.battle);
      if (body.winner_id) {
        const winnerId = body.winner_id;
        setBattleInfo((current) => current ? ({ ...current, ...(body.winner_id === screenPlayerIdRef.current ? { opponent: { ...current.opponent, health: 0 } } : { player: { ...current.player, health: 0 } }) }) : current);
        if (!resultTimerStartedRef.current) { resultTimerStartedRef.current = true; window.setTimeout(() => setGameResult(winnerId === screenPlayerIdRef.current ? 'win' : 'loss'), 900); }
      }
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Не удалось использовать способность героя.');
    } finally {
      finishBattleMutation();
      setHeroAbilitySubmitting(false);
    }
  };

  const submitClickHeroAbility = async (abilityId: string) => {
    const ability = battleInfo?.player.hero_abilities?.find((item) => item.id === abilityId);
    if (!battleInfo || battleInfo.is_spectator || !battleInfo.is_my_turn || !ability?.can_use || heroAbilitySubmitting) return;
    setHeroAbilitySubmitting(true);
    const mutationToken = beginBattleMutation();
    try {
      const body = await postMatchmaking('/api/matchmaking/hero-ability', { ability_id: abilityId, target_type: 'none' });
      applyBattleMutationSnapshot(mutationToken, body.battle);
      if (body.winner_id) {
        const winnerId = body.winner_id;
        if (!resultTimerStartedRef.current) { resultTimerStartedRef.current = true; window.setTimeout(() => setGameResult(winnerId === screenPlayerIdRef.current ? 'win' : 'loss'), 900); }
      }
    } catch (error) {
      setMatchError(error instanceof Error ? error.message : 'Не удалось использовать способность героя.');
    } finally {
      finishBattleMutation();
      setHeroAbilitySubmitting(false);
    }
  };

  const beginHeroAbilityInspection = (ability: AbilityInspection) => {
    heroAbilityInspectTriggeredRef.current = false;
    if (heroAbilityInspectTimerRef.current !== null) window.clearTimeout(heroAbilityInspectTimerRef.current);
    setInspectedHeroAbility(null);
    heroAbilityInspectTimerRef.current = window.setTimeout(() => {
      heroAbilityInspectTriggeredRef.current = true;
      setInspectedHeroAbility(ability);
      heroAbilityInspectTimerRef.current = null;
    }, 400);
  };

  const endHeroAbilityInspection = () => {
    if (heroAbilityInspectTimerRef.current !== null) window.clearTimeout(heroAbilityInspectTimerRef.current);
    heroAbilityInspectTimerRef.current = null;
    setInspectedHeroAbility(null);
  };

  const endCardAbilityInspection = () => {
    endHeroAbilityInspection();
    // Card ability rows have no action on click; clear the shared long-press flag
    // after the pointer event so it cannot suppress the player's next hero action.
    window.setTimeout(() => { heroAbilityInspectTriggeredRef.current = false; }, 0);
  };

  // A long-press description is temporary: release/cancel closes it even when
  // the pointer-up event lands outside the ability badge.
  useEffect(() => {
    const finishInspection = () => endHeroAbilityInspection();
    window.addEventListener('pointerup', finishInspection, true);
    window.addEventListener('pointercancel', finishInspection, true);
    return () => {
      window.removeEventListener('pointerup', finishInspection, true);
      window.removeEventListener('pointercancel', finishInspection, true);
    };
  }, []);

  useEffect(() => {
    const findHeroAbilityTarget = (x: number, y: number) => {
      const element = document.elementFromPoint(x, y) as HTMLElement | null;
      const cardElement = element?.closest('[data-opponent-card]') as HTMLElement | null;
      if (cardElement) {
        const unitId = String(cardElement.dataset.opponentUnitCard || '');
        const target = battleInfo?.opponent_played_cards.find((card) => card.unit_instance_id === unitId);
        return target ? { type: 'card' as const, id: target.id, unitId } : null;
      }
      if (element?.closest('[data-opponent-hero]')) return { type: 'hero' as const };
      return null;
    };
    const move = (event: PointerEvent) => {
      const pending = heroAbilityPointerRef.current;
      if (!pending || pending.pointerId !== event.pointerId) return;
      setHeroAbilityDragPosition(toBattleLocalPointer(event.clientX, event.clientY));
      setHeroAbilityTarget(findHeroAbilityTarget(event.clientX, event.clientY));
    };
    const up = (event: PointerEvent) => {
      const pending = heroAbilityPointerRef.current;
      if (!pending || pending.pointerId !== event.pointerId) return;
      heroAbilityPointerRef.current = null;
      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
      const target = findHeroAbilityTarget(event.clientX, event.clientY);
      setHeroAbilityDragging(false);
      setHeroAbilityDragPosition(null);
      setHeroAbilityTarget(null);
      if (target) void submitDefaultHeroAbility(target);
      else setMatchError('Перетащите способность на героя или карту противника.');
    };
    const cancel = (event: PointerEvent) => {
      const pending = heroAbilityPointerRef.current;
      if (!pending || pending.pointerId !== event.pointerId) return;
      heroAbilityPointerRef.current = null;
      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
      setHeroAbilityDragging(false);
      setHeroAbilityDragPosition(null);
      setHeroAbilityTarget(null);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    return () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', cancel);
    };
  }, [battleInfo, heroAbilitySubmitting]);

  useEffect(() => {
    const handleFieldPointerMove = (event: PointerEvent) => {
      const pending = fieldCardPointerRef.current;
      if (!pending || pending.pointerId !== event.pointerId) return;
      if (Math.hypot(event.clientX - pending.x, event.clientY - pending.y) <= 12) return;
      if (fieldPressTimerRef.current !== null) window.clearTimeout(fieldPressTimerRef.current);
      fieldPressTimerRef.current = null;
      fieldCardPointerRef.current = null;
      setPreviewCard(null);
      if (pending.canAttack && pending.unitId) {
        setAttackingUnitId(pending.unitId);
        setDragPosition(toBattleLocalPointer(event.clientX, event.clientY));
      }
    };
    const handleFieldPointerUp = (event: PointerEvent) => {
      // Release desktop hover suppression even if the pointer has already crossed
      // the drag threshold and fieldCardPointerRef was cleared.
      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
      const pending = fieldCardPointerRef.current;
      if (fieldPressTimerRef.current !== null) window.clearTimeout(fieldPressTimerRef.current);
      fieldPressTimerRef.current = null;
      if (!pending || pending.pointerId !== event.pointerId) return;
      fieldCardPointerRef.current = null;
      setPreviewCard(pending.card);
    };
    const handleFieldPointerCancel = (event: PointerEvent) => {
      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
      const pending = fieldCardPointerRef.current;
      if (fieldPressTimerRef.current !== null) window.clearTimeout(fieldPressTimerRef.current);
      fieldPressTimerRef.current = null;
      if (!pending || pending.pointerId !== event.pointerId) return;
      fieldCardPointerRef.current = null;
      setPreviewCard(null);
    };
    window.addEventListener('pointermove', handleFieldPointerMove);
    window.addEventListener('pointerup', handleFieldPointerUp);
    window.addEventListener('pointercancel', handleFieldPointerCancel);
    return () => {
      window.removeEventListener('pointermove', handleFieldPointerMove);
      window.removeEventListener('pointerup', handleFieldPointerUp);
      window.removeEventListener('pointercancel', handleFieldPointerCancel);
    };
  }, []);

  const screenPlayerIdRef = useRef('');
  useEffect(() => { if (screen.status === 'ready') screenPlayerIdRef.current = screen.player.id; }, [screen]);

  useEffect(() => {
    if (attackingUnitId === null) return;
    const findTarget = (x: number, y: number) => {
      const element = document.elementFromPoint(x, y) as HTMLElement | null;
      const hasDefender = Boolean(battleInfo?.opponent_played_cards.some((item) => item.has_defender));
      const card = element?.closest('[data-opponent-card]') as HTMLElement | null;
      if (card) {
        const targetUnitId = String(card.dataset.opponentUnitCard || '');
        const targetCard = battleInfo?.opponent_played_cards.find((item) => item.unit_instance_id === targetUnitId);
        if (!targetCard || (hasDefender && !targetCard.has_defender)) return null;
        return { type: 'card' as const, id: targetCard.id, unitId: targetUnitId };
      }
      if (!hasDefender && element?.closest('[data-opponent-hero]')) return { type: 'hero' as const };
      return null;
    };
    const move = (event: PointerEvent) => {
      setDragPosition(toBattleLocalPointer(event.clientX, event.clientY));
      setAttackTarget(findTarget(event.clientX, event.clientY));
    };
    const up = (event: PointerEvent) => {
      const target = findTarget(event.clientX, event.clientY);
      if (target) {
        const sourceCard = battleInfo?.played_cards.find((item) => item.unit_instance_id === attackingUnitId);
        const sourceElement = document.querySelector(`[data-attacker-unit-id=\"${attackingUnitId}\"]`) as HTMLElement | null;
        const element = document.elementFromPoint(event.clientX, event.clientY)?.closest('[data-opponent-card], [data-opponent-hero]') as HTMLElement | null;
        if (sourceCard && sourceElement && element) {
          const sourceRect = sourceElement.getBoundingClientRect();
          const targetRect = element.getBoundingClientRect();
          const startPoint = toBattleLocalPointer(sourceRect.left + sourceRect.width / 2, sourceRect.top + sourceRect.height / 2);
          const endPoint = toBattleLocalPointer(targetRect.left + targetRect.width / 2, targetRect.top + targetRect.height / 2);
          setAttackFlight({ card: sourceCard, x: startPoint.x, y: startPoint.y, dx: endPoint.x - startPoint.x, dy: endPoint.y - startPoint.y });
          window.setTimeout(() => setAttackFlight(null), 520);
        }
        void submitAttack(target);
      } else { setAttackingUnitId(null); setAttackTarget(null); setDragPosition(null); }
    };
    const cancel = () => { setAttackingUnitId(null); setAttackTarget(null); setDragPosition(null); };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    return () => { window.removeEventListener('pointermove', move); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', cancel); };
  }, [attackingUnitId, battleInfo, attackAnimating]);

  useEffect(() => {
    if (draggingCardId === null) return;
    const handlePointerMove = (event: PointerEvent) => setDragPosition(toBattleLocalPointer(event.clientX, event.clientY));
    const handlePointerUp = (event: PointerEvent) => {
      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
      const lane = playerBattleLaneRef.current;
      if (!lane) { setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null); return; }
      const rect = lane.getBoundingClientRect();
      const inside = event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom;
      if (!inside) { setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null); return; }
      const playedElements = Array.from(lane.querySelectorAll('[data-played-card="true"]')) as HTMLElement[];
      const pointerPoint = toBattleLocalPointer(event.clientX, event.clientY);
      const centers = playedElements.map((element) => {
        const cardRect = element.getBoundingClientRect();
        return toBattleLocalPointer(cardRect.left + cardRect.width / 2, cardRect.top + cardRect.height / 2).x;
      });
      const insertIndex = centers.filter((center) => pointerPoint.x > center).length;
      void playCardOnBoard(draggingCardId, Math.min(5, insertIndex));
    };
    const handlePointerCancel = (event: PointerEvent) => { if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false; setDraggingCardId(null); setDraggingHandKey(null); setDragPosition(null); };
    window.addEventListener('pointermove', handlePointerMove);
    window.addEventListener('pointerup', handlePointerUp);
    window.addEventListener('pointercancel', handlePointerCancel);
    return () => {
      window.removeEventListener('pointermove', handlePointerMove);
      window.removeEventListener('pointerup', handlePointerUp);
      window.removeEventListener('pointercancel', handlePointerCancel);
    };
  }, [draggingCardId, battleInfo, playingCard]);

  const finishMatchTest = async () => {
    try { await postMatchmaking('/api/matchmaking/finish'); }
    catch (error) { setMatchError(error instanceof Error ? error.message : 'Не удалось завершить тест.'); return; }
    if (matchPollRef.current !== null) window.clearInterval(matchPollRef.current);
    matchPollRef.current = null;
    setSearchOpen(false); setMatchStatus('idle'); setOpponentName(''); setSearchSeconds(0); setBattleInfo(null); setGameResult(null); resultTimerStartedRef.current = false; setView('home');
  };

  const rarities = useMemo(() => {
    const collectionCards = cards.filter((card) => card.rarity.trim().toLowerCase() !== 'limited');
    const unique: string[] = Array.from(new Set<string>(collectionCards.map((card) => card.rarity)));
    return [...RARITY_ORDER.filter((rarity) => unique.includes(rarity)), ...unique.filter((rarity) => !RARITY_ORDER.includes(rarity)).sort()];
  }, [cards]);

  const availableCardCosts = useMemo(() => {
    return Array.from(new Set(
      cards
        .filter((card) => card.rarity.trim().toLowerCase() !== 'limited')
        .map((card) => Number(card.value))
        .filter((value) => Number.isFinite(value) && value >= 0),
    )).sort((a, b) => a - b);
  }, [cards]);

  const visibleCards = useMemo(() => {
    const filtered = cards.filter((card) => {
      if (card.rarity.trim().toLowerCase() === 'limited') return false;
      const rarityMatches = rarityFilter === 'Все редкости' || card.rarity === rarityFilter;
      const costMatches = costFilter === 'all' || Number(card.value) === Number(costFilter);
      const canAddToDeck = card.count > 0 && card.stats_available === true && !card.unavailable && card.rarity.toLowerCase() !== 'highlight';
      return rarityMatches && costMatches && (!onlyDeckEligible || canAddToDeck);
    });
    if (sortMode === 'id') {
      filtered.sort((a, b) => a.id - b.id);
    } else if (sortMode === 'cost-asc' || sortMode === 'cost-desc') {
      const direction = sortMode === 'cost-asc' ? 1 : -1;
      filtered.sort((a, b) => ((Number(a.value) || 0) - (Number(b.value) || 0)) * direction || a.id - b.id);
    } else {
      const direction = sortMode === 'rarity-asc' ? 1 : -1;
      filtered.sort((a, b) => {
        const ai = RARITY_ORDER.indexOf(a.rarity);
        const bi = RARITY_ORDER.indexOf(b.rarity);
        const ar = ai < 0 ? RARITY_ORDER.length : ai;
        const br = bi < 0 ? RARITY_ORDER.length : bi;
        return (ar - br) * direction || a.id - b.id;
      });
    }
    return filtered;
  }, [cards, rarityFilter, costFilter, sortMode, onlyDeckEligible]);

  const availableGameCardCount = useMemo(() => cards.reduce((total, card) => {
    const isAvailableForGame = card.count > 0
      && card.stats_available === true
      && !card.unavailable
      && card.rarity.trim().toLowerCase() !== 'highlight';
    return total + (isAvailableForGame ? card.count : 0);
  }, 0), [cards]);

  const deckAverageCost = useMemo(() => {
    const costs = deckIds
      .map((id) => cards.find((card) => card.id === id)?.value)
      .filter((value): value is number => typeof value === 'number' && Number.isFinite(value));
    if (costs.length === 0) return 0;
    return costs.reduce((total, value) => total + value, 0) / costs.length;
  }, [deckIds, cards]);

  const pageCount = Math.max(1, Math.ceil(visibleCards.length / COLLECTION_PAGE_SIZE));
  const pageCards = visibleCards.slice(page * COLLECTION_PAGE_SIZE, (page + 1) * COLLECTION_PAGE_SIZE);
  const heroPageCount = Math.max(1, Math.ceil(heroCards.length / HERO_PAGE_SIZE));
  const heroPageCards = heroCards.slice(heroPage * HERO_PAGE_SIZE, (heroPage + 1) * HERO_PAGE_SIZE);
  const dictionaryPageCount = Math.max(1, Math.ceil(SORTED_ABILITY_DICTIONARY.length / DICTIONARY_PAGE_SIZE));
  const dictionaryPageItems = SORTED_ABILITY_DICTIONARY.slice(dictionaryPage * DICTIONARY_PAGE_SIZE, (dictionaryPage + 1) * DICTIONARY_PAGE_SIZE);

  useEffect(() => {
    if (screen.status !== 'ready' || !initData) return;
    let stopped = false;
    const ping = async () => {
      try {
        const body = await postMatchmaking('/api/presence');
        if (!stopped && typeof body.online_count === 'number') setOnlineCount(body.online_count);
      } catch { /* presence is best-effort; do not interrupt the app */ }
    };
    void ping();
    const timer = window.setInterval(ping, 15000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [screen.status, initData]);

  useEffect(() => {
    if (!searchOpen || matchStatus !== 'searching') return;
    const tick = async () => {
      if (searchStartedAt.current !== null) setSearchSeconds(Math.floor((Date.now() - searchStartedAt.current) / 1000));
      try {
        const body = await postMatchmaking('/api/matchmaking/status');
        if (body.status === 'matched') {
          setMatchStatus('matched'); setOpponentName(body.opponent_name || 'Игрок');
          if (body.battle) setBattleInfo(body.battle);
        }
      } catch (error) {
        setMatchError(error instanceof Error ? error.message : 'Ошибка проверки поиска.');
      }
    };
    void tick();
    matchPollRef.current = window.setInterval(() => { void tick(); }, 1000);
    return () => { if (matchPollRef.current !== null) window.clearInterval(matchPollRef.current); matchPollRef.current = null; };
  }, [searchOpen, matchStatus, initData]);

  useEffect(() => {
    if (!battleInfo?.hand?.length) return;
    const urls = battleInfo.hand.slice(0, 5).map((card) => card.image_url).filter(Boolean);
    const preloadKey = urls.join('|');
    if (!preloadKey || preloadedBattleImagesRef.current === preloadKey) return;
    preloadedBattleImagesRef.current = preloadKey;
    preloadBattleImages(urls);
  }, [battleInfo]);

  useEffect(() => {
    const attack = battleInfo?.last_attack;
    if (!attack?.event_id || !battleInfo || view !== 'battle') return;
    if (lastAttackEventRef.current === attack.event_id) return;
    lastAttackEventRef.current = attack.event_id;
    // Player clients replay only the opponent's strike. Spectators replay both
    // directions and choose the source/target side from the current viewpoint.
    const spectatorAttackerIsPlayerSide = Boolean(
      battleInfo.is_spectator && attack.attacker_id === battleInfo.spectator_perspective_id
    );
    if (!battleInfo.is_spectator && attack.attacker_id === screenPlayerIdRef.current) return;

    const source = spectatorAttackerIsPlayerSide
      ? (attack.attacker_unit_id
        ? document.querySelector(`[data-attacker-unit-id="${attack.attacker_unit_id}"]`) as HTMLElement | null
        : document.querySelector(`[data-attacker-card-id="${attack.id}"]`) as HTMLElement | null)
      : (attack.attacker_unit_id
        ? document.querySelector(`[data-opponent-unit-card="${attack.attacker_unit_id}"]`) as HTMLElement | null
        : document.querySelector(`[data-opponent-card="${attack.id}"]`) as HTMLElement | null);
    const targetSelector = attack.target_type === 'hero'
      ? (spectatorAttackerIsPlayerSide ? '[data-opponent-hero]' : '[data-player-hero]')
      : attack.target_unit_id
        ? (spectatorAttackerIsPlayerSide ? `[data-opponent-unit-card="${attack.target_unit_id}"]` : `[data-attacker-unit-id="${attack.target_unit_id}"]`)
        : (spectatorAttackerIsPlayerSide ? `[data-opponent-card="${attack.target_card_id}"]` : `[data-attacker-card-id="${attack.target_card_id}"]`);
    const target = document.querySelector(targetSelector) as HTMLElement | null;
    const sourceRect = source?.getBoundingClientRect();
    const targetRect = target?.getBoundingClientRect();
    const boardRect = battleScreenRef.current?.getBoundingClientRect();
    if (!boardRect) return;
    const startX = sourceRect ? sourceRect.left + sourceRect.width / 2 : boardRect.left + boardRect.width / 2;
    const startY = sourceRect ? sourceRect.top + sourceRect.height / 2 : boardRect.top + boardRect.height * (spectatorAttackerIsPlayerSide ? 0.72 : 0.28);
    const endX = targetRect ? targetRect.left + targetRect.width / 2 : boardRect.left + boardRect.width / 2;
    const endY = targetRect ? targetRect.top + targetRect.height / 2 : boardRect.top + boardRect.height * (spectatorAttackerIsPlayerSide ? 0.28 : 0.72);
    setAttackFlight({ card: attack, event_id: attack.event_id, x: startX, y: startY, dx: endX - startX, dy: endY - startY });
    if (target) {
      target.classList.remove('battle-impact-flash');
      void target.offsetWidth;
      window.setTimeout(() => target.classList.add('battle-impact-flash'), 360);
      window.setTimeout(() => target.classList.remove('battle-impact-flash'), 1050);
    }
    // Area Damage also flashes each adjacent unit affected by the same hit.
    const areaTargets = (attack.area_damage_unit_ids || []).map((unitId) => document.querySelector(
      spectatorAttackerIsPlayerSide
        ? `[data-opponent-unit-card="${unitId}"]`
        : `[data-attacker-unit-id="${unitId}"]`,
    ) as HTMLElement | null).filter((item): item is HTMLElement => Boolean(item));
    for (const areaTarget of areaTargets) {
      areaTarget.classList.remove('battle-impact-flash');
      void areaTarget.offsetWidth;
      window.setTimeout(() => areaTarget.classList.add('battle-impact-flash'), 360);
      window.setTimeout(() => areaTarget.classList.remove('battle-impact-flash'), 1050);
    }
    const timer = window.setTimeout(() => setAttackFlight((current) => current?.event_id === attack.event_id ? null : current), 850);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_attack?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_hero_ability;
    if (!event?.event_id || event.event_id === heroAbilityEventRef.current) return;
    heroAbilityEventRef.current = event.event_id;
    setHeroAbilityImpact({ event_id: event.event_id, target_type: event.target_type, target_side: event.target_side, target_unit_id: event.target_unit_id || null });
    if (event.effect === 'explosion') {
      setHeroBombAnimation({ event_id: event.event_id, source_side: event.target_side === 'opponent' ? 'player' : 'opponent' });
      const bombTimeout = window.setTimeout(() => setHeroBombAnimation((current) => current?.event_id === event.event_id ? null : current), 1350);
      return () => window.clearTimeout(bombTimeout);
    }
    if (event.effect === 'solar_energy') {
      setSolarEnergyAnimation({ event_id: event.event_id, unit_ids: event.affected_unit_ids || [] });
      const solarTimeout = window.setTimeout(() => setSolarEnergyAnimation((current) => current?.event_id === event.event_id ? null : current), 1050);
      return () => window.clearTimeout(solarTimeout);
    }
    if (event.effect === 'journalist') {
      const unitIds = event.affected_unit_ids || [];
      setJournalistAnimation({ event_id: event.event_id, unit_ids: unitIds, source_side: event.target_side });
      setHeroAbilityImpact({ event_id: event.event_id, target_type: 'none', target_side: event.target_side });
      const journalistTimeout = window.setTimeout(() => {
        setJournalistAnimation((current) => current?.event_id === event.event_id ? null : current);
        setHeroAbilityImpact((current) => current?.event_id === event.event_id ? null : current);
      }, 3000);
      return () => window.clearTimeout(journalistTimeout);
    }
    const timeout = window.setTimeout(() => setHeroAbilityImpact((current) => current?.event_id === event.event_id ? null : current), 760);
    return () => window.clearTimeout(timeout);
  }, [battleInfo?.last_hero_ability?.event_id]);

  useEffect(() => {
    if (!battleInfo) return;
    const previous = previousBattleRef.current;
    const spectatorPerspectiveChanged = Boolean(
      previous && battleInfo.is_spectator && previous.spectator_perspective_id
      && previous.spectator_perspective_id !== battleInfo.spectator_perspective_id
    );
    if (previous && previous.lobby_id === battleInfo.lobby_id && !spectatorPerspectiveChanged) {
      const destroyed = [
        ...previous.played_cards.filter((oldCard) => !battleInfo.played_cards.some((card) => card.unit_instance_id === oldCard.unit_instance_id)).map((card) => ({ card, side: 'player' as const, unitId: card.unit_instance_id || `player-${card.id}` })),
        ...previous.opponent_played_cards.filter((oldCard) => !battleInfo.opponent_played_cards.some((card) => card.unit_instance_id === oldCard.unit_instance_id)).map((card) => ({ card, side: 'opponent' as const, unitId: card.unit_instance_id || `opponent-${card.id}` })),
      ];
      if (destroyed.length) {
        setDestroyedCards(destroyed);
        window.setTimeout(() => setDestroyedCards([]), 950);
      }
      const previousHandKeys = new Set(previous.hand.map((card, index) => getHandInstanceKey(card, index)));
      const addedHandKeys = battleInfo.hand
        .map((card, index) => getHandInstanceKey(card, index))
        .filter((handKey) => !previousHandKeys.has(handKey));
      if (addedHandKeys.length) {
        setDrawnHandKeys(addedHandKeys);
        window.setTimeout(() => setDrawnHandKeys([]), 1150);
      }
      const discharge = battleInfo.last_discharge;
      if (discharge?.event_id && discharge.event_id !== dischargeEventRef.current) {
        dischargeEventRef.current = discharge.event_id;
        setDischargeAnimation({ event_id: discharge.event_id });
        window.setTimeout(() => setDischargeAnimation((current) => current?.event_id === discharge.event_id ? null : current), 1900);
      }
      const attackEffect = battleInfo.last_attack;
      if (attackEffect?.event_id && attackEffect.event_id !== combatEffectEventRef.current) {
        combatEffectEventRef.current = attackEffect.event_id;
        const dodged = attackEffect.dodge_unit_ids || [];
        const mercenaries = attackEffect.mercenary_unit_ids || [];
        const brokenShields = attackEffect.shield_break_unit_ids || [];
        setAcrobatCards(dodged);
        setMercenaryCards(mercenaries);
        setBrokenShieldUnitIds(brokenShields);
        window.setTimeout(() => { setAcrobatCards([]); setMercenaryCards([]); setBrokenShieldUnitIds([]); }, 850);
      }
      const allUnits = [...battleInfo.played_cards, ...battleInfo.opponent_played_cards];
      const newlyTransformed = allUnits
        .filter((card) => card.transform_event_id && transformEventsRef.current[card.unit_instance_id || String(card.id)] !== card.transform_event_id)
        .map((card) => card.unit_instance_id || String(card.id));
      for (const card of allUnits) {
        const unitKey = card.unit_instance_id || String(card.id);
        if (card.transform_event_id) transformEventsRef.current[unitKey] = card.transform_event_id;
      }
      if (newlyTransformed.length) {
        setTransformedCards(newlyTransformed);
        window.setTimeout(() => setTransformedCards([]), 1100);
      }
      const fatigue = battleInfo.last_fatigue_damage;
      if (fatigue?.event_id && fatigue.event_id !== fatigueEventRef.current) {
        fatigueEventRef.current = fatigue.event_id;
        setFatigueDamage(fatigue);
        window.setTimeout(() => setFatigueDamage((current) => current?.event_id === fatigue.event_id ? null : current), 1900);
      }
      const burn = battleInfo.last_burned_card;
      if (burn?.event_id && burn.event_id !== burnedEventRef.current) {
        burnedEventRef.current = burn.event_id;
        setBurnedCard(burn);
        window.setTimeout(() => setBurnedCard((current) => current?.id === burn.id ? null : current), 2750);
      }
      if (battleInfo.charges > previous.charges || battleInfo.max_charges > previous.max_charges) {
        setChargesPulsing(true);
        window.setTimeout(() => setChargesPulsing(false), 1050);
      }
      if (previous.turn_started_at !== battleInfo.turn_started_at) timeoutTriggeredRef.current = false;
    }
    previousBattleRef.current = battleInfo;
  }, [battleInfo]);

  useEffect(() => {
    const event = battleInfo?.clockmaker_reveal;
    if (!event?.event_id || !event.cards?.length || view !== 'battle' || clockmakerRevealEventRef.current === event.event_id) return;
    clockmakerRevealEventRef.current = event.event_id;
    setClockmakerRevealAnimation({ event_id: event.event_id, cards: event.cards });
    const timer = window.setTimeout(() => setClockmakerRevealAnimation((current) => current?.event_id === event.event_id ? null : current), 4300);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.clockmaker_reveal?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_mind_control;
    if (!event?.event_id || !event.target_unit_id || view !== 'battle' || mindControlEventRef.current === event.event_id) return;
    mindControlEventRef.current = event.event_id;
    setMindControlPendulum({ event_id: event.event_id, target_side: event.target_side, target_unit_id: event.target_unit_id });
    const timer = window.setTimeout(() => setMindControlPendulum((current) => current?.event_id === event.event_id ? null : current), 2650);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_mind_control?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_soul_possession;
    if (!event?.event_id || !event.source_card || !event.target_unit_id || view !== 'battle' || soulPossessionEventRef.current === event.event_id) return;
    soulPossessionEventRef.current = event.event_id;
    setSoulPossessionAnimation(event);
    const timer = window.setTimeout(() => setSoulPossessionAnimation((current) => current?.event_id === event.event_id ? null : current), 2450);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_soul_possession?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_giant_slayer;
    if (!event?.event_id || !event.source_card || !event.victim_card || view !== 'battle' || giantSlayerEventRef.current === event.event_id) return;
    giantSlayerEventRef.current = event.event_id;
    setGiantSlayerAnimation(event);
    const timer = window.setTimeout(() => setGiantSlayerAnimation((current) => current?.event_id === event.event_id ? null : current), 3050);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_giant_slayer?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_luck;
    if (!event?.event_id || !event.source_card || view !== 'battle' || luckEventRef.current === event.event_id) return;
    luckEventRef.current = event.event_id;
    setLuckAnimation(event);
    const timer = window.setTimeout(() => setLuckAnimation((current) => current?.event_id === event.event_id ? null : current), 4700);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_luck?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_summon;
    if (!event?.event_id || view !== 'battle' || summonEventRef.current === event.event_id) return;
    summonEventRef.current = event.event_id;
    setSummonedUnitIds((current) => Array.from(new Set([...current, event.summoned_unit_id])));
    const timer = window.setTimeout(() => setSummonedUnitIds((current) => current.filter((id) => id !== event.summoned_unit_id)), 1350);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_summon?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_resistance_summon;
    if (!event?.event_id || view !== 'battle' || resistanceSummonEventRef.current === event.event_id) return;
    resistanceSummonEventRef.current = event.event_id;
    const unitIds = (event.summons || []).map((item) => item.unit_id).filter(Boolean);
    if (!unitIds.length) return;
    setSummonedUnitIds((current) => Array.from(new Set([...current, ...unitIds])));
    const timer = window.setTimeout(() => setSummonedUnitIds((current) => current.filter((id) => !unitIds.includes(id))), 1500);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_resistance_summon?.event_id, view]);

  useEffect(() => {
    const event = battleInfo?.last_ally_shield;
    if (!event?.event_id || view !== 'battle' || allyShieldEventRef.current === event.event_id) return;
    allyShieldEventRef.current = event.event_id;
    setGrantedShieldUnitIds([event.target_unit_id]);
    const timer = window.setTimeout(() => setGrantedShieldUnitIds((current) => current.filter((id) => id !== event.target_unit_id)), 1050);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.last_ally_shield?.event_id, view]);

  useEffect(() => {
    if (view !== 'battle') return;
    for (const event of battleInfo?.last_hero_effects || []) {
      if (!event?.event_id || heroEffectEventsRef.current.includes(event.event_id)) continue;
      heroEffectEventsRef.current = [...heroEffectEventsRef.current.slice(-49), event.event_id];
      const animation = { event_id: event.event_id, effect: event.effect, amount: event.amount };
      if (event.target === 'player') {
        setPlayerHeroEffect(animation);
        window.setTimeout(() => setPlayerHeroEffect((current) => current?.event_id === event.event_id ? null : current), 1150);
      } else {
        setOpponentHeroEffect(animation);
        window.setTimeout(() => setOpponentHeroEffect((current) => current?.event_id === event.event_id ? null : current), 1150);
      }
    }
  }, [battleInfo?.last_hero_effects, view]);

  useEffect(() => {
    if (view !== 'battle' || !battleInfo?.lobby_id || battleInfo.is_spectator || readyLobbyRef.current === battleInfo.lobby_id) return;
    readyLobbyRef.current = battleInfo.lobby_id;
    void postMatchmaking('/api/matchmaking/ready').then((body) => {
      if (body.battle) setBattleInfo(body.battle);
    }).catch(() => {
      // The regular battlefield status poll retries the connection state.
      readyLobbyRef.current = '';
    });
  }, [view, battleInfo?.lobby_id, initData]);

  useEffect(() => {
    if (!battleInfo?.game_started || !battleInfo.turn_started_at || view !== 'battle' || battleInfo.is_spectator) return;
    const update = () => {
      const turnDuration = Math.max(60, Number(battleInfo.turn_duration_seconds) || 60);
      const elapsedSeconds = Math.max(0, Math.floor(Date.now() / 1000 - battleInfo.turn_started_at));
      const remaining = Math.max(0, turnDuration - elapsedSeconds);
      setTurnSeconds(remaining);
      if (remaining <= 0 && !timeoutTriggeredRef.current && !turnSubmitting) {
        timeoutTriggeredRef.current = true;
        void endBattleTurn(true);
      }
    };
    update();
    const timer = window.setInterval(update, 250);
    return () => window.clearInterval(timer);
  }, [battleInfo?.turn_started_at, battleInfo?.turn_duration_seconds, view, turnSubmitting]);

  useEffect(() => {
    if (!battleInfo?.lobby_id || !battleInfo.game_started || battleInfo.is_spectator) return;
    setFirstTurnNotice(`${battleInfo.first_player_name} ходит первым!`);
    const timer = window.setTimeout(() => setFirstTurnNotice(''), 2800);
    return () => window.clearTimeout(timer);
  }, [battleInfo?.lobby_id, battleInfo?.game_started]);

  useEffect(() => {
    if (!searchOpen || matchStatus !== 'matched' || !battleInfo) return;
    const timer = window.setTimeout(() => {
      setSearchOpen(false);
      setView('battle');
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [searchOpen, matchStatus, battleInfo]);

  useEffect(() => {
    if (view !== 'battle' || battleInfo?.is_spectator) return;
    let stopped = false;
    let pollInFlight = false;
    const check = async () => {
      // Do not overlap status requests: slow mobile responses can otherwise arrive
      // out of order and briefly restore a card removed by a newer attack.
      if (stopped || pollInFlight || battleMutationsInFlightRef.current > 0) return;
      pollInFlight = true;
      const requestEpoch = battleSnapshotEpochRef.current;
      try {
        const body = await postMatchmaking('/api/matchmaking/status');
        const snapshotIsCurrent = !stopped
          && requestEpoch === battleSnapshotEpochRef.current
          && battleMutationsInFlightRef.current === 0;
        if (!snapshotIsCurrent) return;
        if (body.status === 'finished') {
          if (body.winner_id) {
            const winnerId = body.winner_id;
            setBattleInfo((current) => current ? ({ ...current, ...(body.winner_id === screenPlayerIdRef.current ? { opponent: { ...current.opponent, health: 0 } } : { player: { ...current.player, health: 0 } }) }) : current);
            if (!resultTimerStartedRef.current) { resultTimerStartedRef.current = true; window.setTimeout(() => setGameResult(winnerId === screenPlayerIdRef.current ? 'win' : 'loss'), 2850); }
          }
          else { setView('home'); setBattleInfo(null); setMatchStatus('idle'); }
        } else if (body.status === 'matched' && body.battle) {
          setBattleInfo(body.battle);
          if (!body.battle.game_started) {
            void postMatchmaking('/api/matchmaking/ready').then((readyBody) => {
              if (!stopped && requestEpoch === battleSnapshotEpochRef.current && battleMutationsInFlightRef.current === 0 && readyBody.battle) setBattleInfo(readyBody.battle);
            }).catch(() => { /* retry on the next status poll */ });
          }
        }
      } catch { /* a temporary polling error must not close the battlefield */ }
      finally { pollInFlight = false; }
    };
    void check();
    const timer = window.setInterval(() => { void check(); }, 2000);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [view, initData, battleInfo?.is_spectator]);

  useEffect(() => {
    if (view !== 'battle' || !battleInfo?.is_spectator || !battleInfo.lobby_id || spectatorFinished) return;
    let stopped = false;
    const checkSpectatorMatch = async () => {
      try {
        const body = await postMatchmaking('/api/spectator/watch', { lobby_id: battleInfo.lobby_id });
        if (stopped) return;
        if (body.finished || body.status === 'finished') {
          setSpectatorFinished(true);
          return;
        }
        if (body.battle) {
          setBattleInfo(body.battle);
          setSpectatorFinished(false);
        }
      } catch {
        // Keep the last complete snapshot visible during transient network issues.
      }
    };
    void checkSpectatorMatch();
    const timer = window.setInterval(checkSpectatorMatch, 1500);
    return () => { stopped = true; window.clearInterval(timer); };
  }, [view, battleInfo?.is_spectator, battleInfo?.lobby_id, initData, spectatorFinished]);

  useEffect(() => {
    if (view !== 'spectator-list') return;
    const timer = window.setInterval(() => {
      void postMatchmaking('/api/spectator/active')
        .then((body) => { const nextMatches = Array.isArray(body.matches) ? body.matches : []; setSpectatorMatches(nextMatches); setSpectatorPage((current) => Math.min(current, Math.max(0, Math.ceil(nextMatches.length / 6) - 1))); })
        .catch(() => { /* keep the last list */ });
    }, 8000);
    return () => window.clearInterval(timer);
  }, [view, initData]);

  useEffect(() => {
    const desktopQuery = window.matchMedia('(hover: hover) and (pointer: fine) and (min-width: 700px)');
    const updateDesktopMode = () => setIsDesktopClient(desktopQuery.matches);
    updateDesktopMode();
    desktopQuery.addEventListener?.('change', updateDesktopMode);
    return () => desktopQuery.removeEventListener?.('change', updateDesktopMode);
  }, []);

  useEffect(() => {
    const telegramViewport = getTelegramBattleViewport();
    const updateFullscreen = () => setIsFullscreen(Boolean(document.fullscreenElement || telegramViewport?.isFullscreen));
    document.addEventListener('fullscreenchange', updateFullscreen);
    telegramViewport?.onEvent?.('fullscreenChanged', updateFullscreen);
    updateFullscreen();
    return () => {
      document.removeEventListener('fullscreenchange', updateFullscreen);
      telegramViewport?.offEvent?.('fullscreenChanged', updateFullscreen);
    };
  }, []);

  // Fullscreen and landscape are app-wide, not battle-only.
  // Telegram lockOrientation() locks the current mode; request landscape
  // through Screen Orientation API from the launch button when possible.
  useEffect(() => {
    const telegram = getTelegramBattleViewport();
    const isTouchDevice = window.matchMedia('(hover: none) and (pointer: coarse)').matches;
    if (!isTouchDevice) { setLandscapeGateVisible(false); return; }
    setLandscapeGateVisible(true);

    try { telegram?.setHeaderColor?.('#10131c'); } catch { /* older Telegram client */ }
    try { telegram?.setBackgroundColor?.('#10131c'); } catch { /* older Telegram client */ }
    try { telegram?.setBottomBarColor?.('#10131c'); } catch { /* older Telegram client */ }
    try { telegram?.expand?.(); } catch { /* older Telegram client */ }

    const onOrientationChange = () => {
      if (window.matchMedia('(orientation: landscape)').matches) {
        setLandscapeGateVisible(false); setLandscapeGateMessage('');
        try { telegram?.lockOrientation?.(); } catch { /* optional Telegram API */ }
      } else {
        setLandscapeGateVisible(true);
        setLandscapeGateMessage('Игра работает только горизонтально. Поверните устройство.');
      }
    };
    const onFullscreenChange = () => setIsFullscreen(Boolean(telegram?.isFullscreen || document.fullscreenElement));
    window.addEventListener('orientationchange', onOrientationChange);
    window.addEventListener('resize', onOrientationChange);
    document.addEventListener('fullscreenchange', onFullscreenChange);
    telegram?.onEvent?.('fullscreenChanged', onFullscreenChange);

    // Best-effort startup request. Clients requiring a user gesture retry
    // from the visible launch gate.
    try { telegram?.requestFullscreen?.(); } catch { /* retry on tap */ }
    if (window.matchMedia('(orientation: landscape)').matches) {
      setLandscapeGateMessage('Нажмите, чтобы открыть игру на весь экран.');
    } else {
      setLandscapeGateMessage('Для игры нужен горизонтальный экран. Нажмите кнопку и поверните устройство.');
    }

    return () => {
      window.removeEventListener('orientationchange', onOrientationChange);
      window.removeEventListener('resize', onOrientationChange);
      document.removeEventListener('fullscreenchange', onFullscreenChange);
      telegram?.offEvent?.('fullscreenChanged', onFullscreenChange);
    };
  }, []);

  const launchLandscapeMode = async () => {
    const telegram = getTelegramBattleViewport();
    try { telegram?.expand?.(); } catch { /* ignore */ }
    try { telegram?.setHeaderColor?.('#10131c'); } catch { /* ignore */ }
    try { telegram?.setBackgroundColor?.('#10131c'); } catch { /* ignore */ }
    try { telegram?.setBottomBarColor?.('#10131c'); } catch { /* ignore */ }
    try {
      if (telegram?.requestFullscreen) telegram.requestFullscreen();
      else if (document.documentElement.requestFullscreen) await document.documentElement.requestFullscreen();
    } catch { /* fullscreen may be unavailable */ }

    let orientationLocked = false;
    try {
      const orientation = getScreenOrientationLockApi();
      if (orientation?.lock) { await orientation.lock('landscape'); orientationLocked = true; }
    } catch { /* denied by browser or OS */ }

    if (window.matchMedia('(orientation: landscape)').matches) {
      try { telegram?.lockOrientation?.(); } catch { /* optional Telegram API */ }
      setLandscapeGateVisible(false); setLandscapeGateMessage('');
      setIsFullscreen(Boolean(telegram?.isFullscreen || document.fullscreenElement));
    } else {
      setLandscapeGateVisible(true);
      setLandscapeGateMessage(orientationLocked ? 'Ожидаем переключения экрана…' : 'Автоматический поворот недоступен. Поверните телефон горизонтально вручную.');
    }
  };

  const toggleBattleFullscreen = async () => {
    const telegramViewport = getTelegramBattleViewport();
    const root = document.documentElement as HTMLElement & { webkitRequestFullscreen?: () => Promise<void> | void };
    try {
      if (telegramViewport?.isFullscreen) {
        await telegramViewport.exitFullscreen?.();
        setIsFullscreen(false);
      } else if (document.fullscreenElement) {
        await document.exitFullscreen();
        setIsFullscreen(false);
      } else if (telegramViewport?.requestFullscreen) {
        await telegramViewport.requestFullscreen();
        try { await getScreenOrientationLockApi()?.lock?.('landscape'); } catch { /* optional */ }
        setIsFullscreen(Boolean(telegramViewport.isFullscreen || document.fullscreenElement));
      } else if (root.requestFullscreen) {
        await root.requestFullscreen();
        setIsFullscreen(Boolean(document.fullscreenElement));
      } else if (root.webkitRequestFullscreen) {
        await root.webkitRequestFullscreen();
        setIsFullscreen(Boolean(document.fullscreenElement));
      }
    } catch { /* Fullscreen can be blocked by the browser or Telegram client. */ }
  };

  return (
    <main className="app-shell">
      <div className="ambient ambient-one" />
      <div className="ambient ambient-two" />
      {screen.status === 'loading' && (
        <section className="status-panel" aria-live="polite">
          <div className="loader-emblem">✦</div><p className="eyebrow">ПОДГОТОВКА К АРЕНЕ</p><h1>Проверяем аккаунт</h1>
          <p className="muted">Связываемся с твоим профилем коллекционера…</p><div className="loading-line"><span /></div>
        </section>
      )}
      {screen.status === 'error' && (
        <section className="status-panel error-panel" aria-live="polite">
          <div className="status-icon">!</div><p className="eyebrow">НЕ УДАЛОСЬ ВОЙТИ</p><h1>Доступ к арене закрыт</h1>
          <p className="muted">{screen.message}</p><p className="hint">После запуска бота командой /start вернись сюда и открой Mini App ещё раз.</p>
        </section>
      )}

      {screen.status === 'ready' && view === 'home' && (
        <div className="home-screen">
          <section className="welcome-section">
            <div className="welcome-copy">
              <p className="eyebrow"><span className="eyebrow-line" /> ТВОЯ СЛЕДУЮЩАЯ БИТВА НАЧИНАЕТСЯ ЗДЕСЬ</p>
              <h1>Добро пожаловать,<br /><span>{screen.player.first_name}</span></h1>
              <div className="player-chip"><span className="player-chip-icon">♜</span><span>ПРОФИЛЬ КОЛЛЕКЦИОНЕРА</span><b>ПОДКЛЮЧЁН</b></div>
            </div>
            <div className="hero-art" aria-hidden="true">
              <div className="orbit orbit-outer" /><div className="orbit orbit-inner" /><div className="rune rune-top">✧</div><div className="rune rune-left">✦</div><div className="rune rune-right">✧</div>
              <div className="hero-card card-back"><div className="card-inner"><span className="card-glyph">♜</span></div></div>
              <div className="hero-card card-front"><div className="card-inner"><span className="card-glyph">⚔</span><span className="card-caption">THE ARENA</span></div></div>
            </div>
          </section>
          <section className="menu-section">
            <div className="section-heading"><div><h2>Главное меню</h2></div><div className="home-heading-meta">{isDesktopClient && <button type="button" className="home-fullscreen-toggle" onClick={() => void toggleBattleFullscreen()}>{isFullscreen ? '↙ Выйти из полного экрана' : '⛶ Полный экран'}</button>}<div className="online-indicator"><span /> <b>{onlineCount}</b> ОНЛАЙН</div></div></div>
            <div className="menu-grid">
              <button className="menu-card battle-card active-menu-card" type="button" onClick={startGameSearch}>
                <span className="menu-icon battle-icon">⚔</span><span className="menu-card-copy"><span className="menu-card-title">Поиск игры</span><span className="menu-card-description">Найди достойного противника</span></span><span className="menu-arrow">↗</span>
              </button>
              <button className="menu-card collection-card active-menu-card" type="button" onClick={openCollection}>
                <span className="menu-icon collection-icon">▤</span><span className="menu-card-copy"><span className="menu-card-title">Коллекция</span><span className="menu-card-description">Твои карты и будущие колоды</span></span><span className="menu-arrow">↗</span>
              </button>
              <button className="menu-card hero-menu-card active-menu-card" type="button" onClick={() => void openHero()}>
                <span className="menu-icon hero-menu-icon">♜</span><span className="menu-card-copy"><span className="menu-card-title">Герой</span><span className="menu-card-description">Выбери аватар для поля боя</span></span><span className="menu-arrow">↗</span>
              </button>
              <button className="menu-card dictionary-menu-card active-menu-card" type="button" onClick={() => { setDictionaryPage(0); setView('dictionary'); }}>
                <span className="menu-icon dictionary-menu-icon">📖</span><span className="menu-card-copy"><span className="menu-card-title">Словарь</span><span className="menu-card-description">Все способности и их правила</span></span><span className="menu-arrow">↗</span>
              </button>
            </div>
            <button type="button" className="spectator-mode-button" onClick={() => void openSpectatorList()}>
              <span className="spectator-mode-icon">◉</span>
              <span><b>Режим наблюдателя</b><small>Смотреть уже начатые матчи других игроков</small></span>
              <span className="menu-arrow">↗</span>
            </button>
          </section>
          <footer className="footer"><span>ТВОЯ КОЛЛЕКЦИЯ · ТВОЯ ИСТОРИЯ</span><span className="footer-divider" /><span>ПРОЕКТ В РАЗРАБОТКЕ</span></footer>
        </div>
      )}

      {screen.status === 'ready' && view === 'spectator-list' && (
        <section className="spectator-screen">
          <header className="spectator-screen-header">
            <button className="back-button" type="button" onClick={() => setView('home')}>← В меню</button>
            <div className="spectator-heading-copy">
              <p className="eyebrow">ПРЯМОЙ ЭФИР АРЕНЫ</p>
              <h1>Активные матчи</h1>
              <p>Камера автоматически переключается на сторону игрока, чей сейчас ход.</p>
            </div>
            <button className="spectator-refresh-button" type="button" onClick={() => void refreshSpectatorMatches()} disabled={spectatorLoading}>
              {spectatorLoading ? 'Обновление…' : '↻ Обновить'}
            </button>
          </header>
          {spectatorError && <div className="spectator-error" role="alert">{spectatorError}</div>}
          {spectatorLoading && spectatorMatches.length === 0 ? (
            <div className="spectator-empty-state">Ищем матчи, которые уже начались…</div>
          ) : spectatorMatches.length === 0 ? (
            <div className="spectator-empty-state"><span>◉</span><b>Сейчас нет активных матчей</b><small>Когда другие игроки начнут сражения, они появятся здесь.</small></div>
          ) : (
            <div className="spectator-match-grid">
              {spectatorMatches.slice(spectatorPage * 6, spectatorPage * 6 + 6).map((match) => (
                <article className="spectator-match-card" key={match.lobby_id}>
                  <div className="spectator-match-players">
                    <b>{match.player1_name}</b><span>VS</span><b>{match.player2_name}</b>
                  </div>
                  <div className="spectator-match-meta">
                    <span className="spectator-live-dot" />
                    <span>Сейчас ходит: <strong>{match.turn_player_name}</strong></span>
                  </div>
                  <div className="spectator-match-meta spectator-match-cards-count">
                    <span>Карты на поле: {match.player1_units_count + match.player2_units_count}</span>
                  </div>
                  <button type="button" className="spectator-watch-button" onClick={() => void watchSpectatorMatch(match.lobby_id)}>◉ Наблюдать</button>
                </article>
              ))}
            </div>
          )}
          {spectatorMatches.length > 6 && <div className="spectator-pagination">
            <button type="button" onClick={() => setSpectatorPage((current) => Math.max(0, current - 1))} disabled={spectatorPage === 0}>←</button>
            <span>Страница <b>{spectatorPage + 1}</b> из <b>{Math.ceil(spectatorMatches.length / 6)}</b></span>
            <button type="button" onClick={() => setSpectatorPage((current) => Math.min(Math.ceil(spectatorMatches.length / 6) - 1, current + 1))} disabled={spectatorPage >= Math.ceil(spectatorMatches.length / 6) - 1}>→</button>
          </div>}
        </section>
      )}

      {screen.status === 'ready' && view === 'dictionary' && (
        <section className="collection-screen dictionary-screen">
          <div className="collection-heading">
            <button className="back-button" onClick={() => setView('home')} type="button">← В меню</button>
            <p className="eyebrow">СПРАВОЧНИК АРЕНЫ</p>
            <h1>Словарь способностей</h1>
            <p className="collection-subtitle">Здесь собраны все способности, которые сейчас реализованы в игре.</p>
          </div>
          <div className="ability-dictionary-list">
            {dictionaryPageItems.map((ability) => (
              <article className="ability-dictionary-item" key={ability.type}>
                <div className="ability-dictionary-icon">{ability.icon}</div>
                <div className="ability-dictionary-copy">
                  <h2>{ability.dictionaryName || ability.name}</h2>
                  <p>{ability.description}</p>
                  <small>{ability.timing}</small>
                </div>
              </article>
            ))}
          </div>
          <div className="collection-pagination dictionary-pagination">
            <button type="button" onClick={() => setDictionaryPage((current) => Math.max(0, current - 1))} disabled={dictionaryPage === 0} aria-label="Предыдущая страница способностей">←</button>
            <span>Страница <b>{dictionaryPage + 1}</b> из <b>{dictionaryPageCount}</b></span>
            <button type="button" onClick={() => setDictionaryPage((current) => Math.min(dictionaryPageCount - 1, current + 1))} disabled={dictionaryPage >= dictionaryPageCount - 1} aria-label="Следующая страница способностей">→</button>
          </div>
        </section>
      )}

      {screen.status === 'ready' && view === 'hero' && (
        <section className="collection-screen hero-screen">
          <div className="collection-heading">
            <button className="back-button" onClick={() => setView('home')} type="button">← В меню</button>
            <p className="eyebrow">АРХИВ ГЕРОЕВ</p>
            <h1>Мой герой</h1>
            <p className="collection-subtitle">Выберите базового героя или одну из своих карт <b>Limited</b> — выбранный герой появится в бою.</p>
          </div>
          {heroLoading && <div className="collection-message">Загружаем доступных героев…</div>}
          {heroError && <div className="collection-message collection-error">{heroError}<button type="button" onClick={() => void openHero()}>Повторить</button></div>}
          {!heroLoading && !heroError && <>
            {heroNotice && <p className="hero-notice">{heroNotice}</p>}
            <div className="cards-grid hero-cards-grid">
              <article className="collection-card-item owned hero-card-item hero-base-card card-expandable">
                <button className="card-artwork card-artwork-button" type="button" onClick={() => setSelectedCard({ id: -1, title: 'DC PD Officer', rarity: 'Default', media_type: 'image', image_url: '/heroes/dc-pd-officer.png', count: 1 })} aria-label="Подробно рассмотреть DC PD Officer">
                  <img src="/heroes/dc-pd-officer.png" alt="DC PD Officer" loading="lazy" decoding="async" />
                </button>
                <div className="card-title" title="DC PD Officer">DC PD Officer</div>
                <div className="card-rarity">Default</div>
                <div className="hero-card-health">♥ 20 здоровья</div>
                <div className="hero-base-ability">
                  <div className="hero-base-ability-heading"><span>🎯</span><b>ВЫСТРЕЛ</b><small>1 ⚡ · 1 раз за ход</small></div>
                  <p>Наносит 1 урон любой выбранной цели противника, игнорируя «Защитника».</p>
                </div>
                <button className="hero-choose-button" type="button" disabled={heroSaving || selectedHeroId === null} onClick={() => void chooseHero(null)}>{selectedHeroId === null ? 'Выбран' : heroSaving ? 'Сохраняем…' : 'Выбрать героя'}</button>
              </article>
              {heroPageCards.map((card) => <article className="collection-card-item owned hero-card-item card-expandable" key={card.id}>
                <button className="card-artwork card-artwork-button" type="button" disabled={!card.image_url} onClick={() => setSelectedCard(card)} aria-label={`Подробно рассмотреть ${card.title}`}>
                  {card.image_url ? <CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} /> : <span className="card-unavailable">Недоступно</span>}
                  <span className="card-id">#{card.id}</span>
                </button>
                <div className="card-title" title={card.title}>{card.title}</div>
                <div className="card-rarity">LIMITED</div>
                <div className="hero-card-health">♥ {card.hero_health ?? 20} здоровья</div>
                {getCardAbilityDescriptions(card.effects).filter((ability) => ability.type.startsWith('hero_')).map((ability) => (
                  <div className="hero-base-ability hero-limited-ability" key={`${card.id}-${ability.type}`}>
                    <div className="hero-base-ability-heading"><span>{ability.icon}</span><b>{ability.name.toLocaleUpperCase('ru-RU')}</b><small>{ability.type === 'hero_black_lanterns' || ability.type === 'hero_resistance' ? 'ПАССИВНАЯ' : ability.type === 'hero_director' ? 'АКТИВНАЯ · 1 ♥' : `АКТИВНАЯ · ${ability.type === 'hero_explosion' ? '2' : '3'} ⚡`}</small></div>
                    <p>{ability.description}</p>
                  </div>
                ))}
                <button className="hero-choose-button" type="button" disabled={heroSaving || !card.image_url || selectedHeroId === card.id} onClick={() => void chooseHero(card.id)}>{selectedHeroId === card.id ? 'Выбран' : heroSaving ? 'Сохраняем…' : 'Выбрать героя'}</button>
              </article>)}
              {heroCards.length === 0 && <div className="empty-collection hero-empty-state">У вас пока нет карт с отметкой героя. Полученные карты появятся здесь.</div>}
            </div>
            {heroPageCount > 1 && <div className="collection-pagination hero-pagination">
              <button type="button" onClick={() => setHeroPage((current) => Math.max(0, current - 1))} disabled={heroPage === 0} aria-label="Предыдущая страница героев">←</button>
              <span>Страница <b>{heroPage + 1}</b> из <b>{heroPageCount}</b></span>
              <button type="button" onClick={() => setHeroPage((current) => Math.min(heroPageCount - 1, current + 1))} disabled={heroPage >= heroPageCount - 1} aria-label="Следующая страница героев">→</button>
            </div>}
          </>}
        </section>
      )}

      {screen.status === 'ready' && view === 'battle' && battleInfo && (
        <section ref={battleScreenRef} className={`battle-screen${battleInfo.is_spectator ? ' battle-screen-spectator' : ''}`} style={{ position: 'relative' }} aria-label={battleInfo.is_spectator ? 'Наблюдение за матчем' : 'Поле боя'} onContextMenu={(event) => event.preventDefault()} onDragStart={(event) => event.preventDefault()}>
          {battleInfo.is_spectator && <div className="battle-spectator-banner">◉ НАБЛЮДАТЕЛЬ · ХОД: {battleInfo.turn_player_name}</div>}
          {isDesktopClient && <button type="button" className="battle-fullscreen-button battle-fullscreen-desktop-only" onClick={() => void toggleBattleFullscreen()}>{isFullscreen ? '↙ Выйти из полного экрана' : '⛶ Полный экран'}</button>}
          <div className="battle-board">
            {clockmakerRevealAnimation && <div key={clockmakerRevealAnimation.event_id} className="battle-clockmaker-reveal" role="status" aria-live="polite">
              <div className="battle-clockmaker-reveal-panel">
                <span className="battle-clockmaker-reveal-kicker">СЕКРЕТ КОЛОДЫ</span>
                <strong>⏱ ЧАСОВЩИК ОБНАРУЖЕН</strong>
                <p>Ходы владельца этой карты длятся на <b>15 секунд дольше</b>.</p>
                <div className="battle-clockmaker-reveal-cards">
                  {clockmakerRevealAnimation.cards.map((card) => <div className={`battle-clockmaker-reveal-card${getRarityFrameClass(card.rarity)}`} key={`${clockmakerRevealAnimation.event_id}-${card.owner_side}-${card.id}`}>
                    <div className="battle-clockmaker-reveal-art"><CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} draggable={false} /><span>⏱</span></div>
                    <b>{card.title}</b>
                    <small>{card.owner_name} · +15 секунд к ходу</small>
                  </div>)}
                </div>
                <span className="battle-clockmaker-reveal-return">КАРТА ВОЗВРАЩЕНА В СЛУЧАЙНОЕ МЕСТО КОЛОДЫ</span>
              </div>
            </div>}
            {soulPossessionAnimation && <div key={soulPossessionAnimation.event_id} className={`battle-soul-possession-animation to-${soulPossessionAnimation.target_side}`} aria-hidden="true">
              <div className={`battle-soul-possession-projectile${getRarityFrameClass(soulPossessionAnimation.source_card.rarity)}`}>
                <CardMedia src={soulPossessionAnimation.source_card.image_url} mediaType={soulPossessionAnimation.source_card.media_type} alt="" draggable={false} />
                <span>👻</span>
              </div>
              <strong>ВСЕЛЕНИЕ ДУШИ</strong>
              <small>АТАКА И СПОСОБНОСТИ ПЕРЕДАНЫ</small>
            </div>}
            {giantSlayerAnimation && <div key={giantSlayerAnimation.event_id} className={`battle-giant-slayer-animation from-${giantSlayerAnimation.source_side}`} aria-hidden="true">
              <strong className="battle-giant-slayer-title">🗡️ УБИЙЦА ВЕЛИКАНОВ</strong>
              <div className="battle-giant-slayer-cards">
                <div className={`battle-giant-slayer-card killer${getRarityFrameClass(giantSlayerAnimation.source_card.rarity)}`}>
                  <CardMedia src={giantSlayerAnimation.source_card.image_url} mediaType={giantSlayerAnimation.source_card.media_type} alt="" draggable={false} />
                  <b>{giantSlayerAnimation.source_card.title}</b><small>ПРИЧИНА УНИЧТОЖЕНИЯ</small>
                </div>
                <span className="battle-giant-slayer-impact">⚔</span>
                <div className={`battle-giant-slayer-card victim${getRarityFrameClass(giantSlayerAnimation.victim_card.rarity)}${giantSlayerAnimation.victim_reborn ? ' victim-reborn' : ''}`}>
                  <CardMedia src={giantSlayerAnimation.victim_card.image_url} mediaType={giantSlayerAnimation.victim_card.media_type} alt="" draggable={false} />
                  <b>{giantSlayerAnimation.victim_card.title}</b><small>{giantSlayerAnimation.victim_reborn ? 'ВОЗРОДИЛАСЬ' : 'УНИЧТОЖЕНА · МАКСИМАЛЬНАЯ АТАКА'}</small>
                </div>
              </div>
            </div>}
            {luckAnimation && <div key={luckAnimation.event_id} className={`battle-luck-animation ${luckAnimation.lucky ? 'is-lucky' : 'is-unlucky'} from-${luckAnimation.source_side}`} role="status" aria-live="polite">
              <div className="battle-luck-panel">
                <span className="battle-luck-kicker">▶ СПОСОБНОСТЬ ПРИ РОЗЫГРЫШЕ</span>
                <strong className="battle-luck-title">🪙 УДАЧА</strong>
                <div className="battle-luck-stage">
                  <div className={`battle-luck-card${getRarityFrameClass(luckAnimation.source_card.rarity)}`}>
                    <CardMedia src={luckAnimation.source_card.image_url} mediaType={luckAnimation.source_card.media_type} alt="" draggable={false} />
                    <b>{luckAnimation.source_card.title}</b>
                  </div>
                  <div className="battle-luck-coin-stage" aria-hidden="true">
                    <div className="battle-luck-coin">
                      <span className="battle-luck-coin-face battle-luck-coin-front">★</span>
                      <span className="battle-luck-coin-face battle-luck-coin-back">✕</span>
                    </div>
                    <i className="battle-luck-coin-shadow" />
                  </div>
                </div>
                <div className="battle-luck-result">
                  <strong>{luckAnimation.lucky ? 'УДАЧНЫЙ БРОСОК!' : 'НЕУДАЧНЫЙ БРОСОК'}</strong>
                  <p>{luckAnimation.lucky ? 'Атака и здоровье удвоены' : 'Атака и здоровье уменьшены вдвое'}</p>
                  <div className="battle-luck-stats">
                    <span>⚔ {luckAnimation.attack_before} → <b>{luckAnimation.attack_after}</b></span>
                    <span>♥ {luckAnimation.hp_before} → <b>{luckAnimation.hp_after}</b></span>
                  </div>
                </div>
              </div>
            </div>}
            {journalistAnimation && <div key={journalistAnimation.event_id} className={`battle-journalist-animation journalist-from-${journalistAnimation.source_side}`} aria-hidden="true">
              <div className="journalist-magic-wash" />
              <div className="journalist-ink-trail">
                <img src="/hero-abilities/journalist-ink-trail.png" alt="" />
              </div>
              <img className="journalist-ink-pot" src="/hero-abilities/journalist-ink-pot.png" alt="" />
              <img className="journalist-quill" src="/hero-abilities/journalist-quill.png" alt="" />
              <div className="journalist-effect-caption">ПЕРО ПЕРЕПИСЫВАЕТ СУДЬБУ</div>
            </div>}
            {heroBombAnimation && <div key={heroBombAnimation.event_id} className={`battle-hero-bomb-flight from-${heroBombAnimation.source_side}`} aria-hidden="true"><span>💣</span><i /></div>}
            {heroBombAnimation && <div key={`blast-${heroBombAnimation.event_id}`} className={`battle-hero-bomb-blast at-${heroBombAnimation.source_side === 'player' ? 'opponent' : 'player'}`} aria-hidden="true"><i /><b>💥</b></div>}
            <div className="battle-half opponent-half">
              <div className={`battle-opponent-hero${attackTarget?.type === 'hero' ? ' attack-target-active' : ''}${heroAbilityTarget?.type === 'hero' || (heroAbilityImpact?.target_type === 'hero' && heroAbilityImpact.target_side === 'opponent') ? ' hero-ability-target-active' : ''}${heroAbilityImpact?.target_type === 'hero' && heroAbilityImpact.target_side === 'opponent' ? ' battle-hero-ability-hit' : ''}${battleInfo.opponent.health <= 0 ? ' hero-shattering' : ''}`} data-opponent-hero="true">
                {battleInfo.opponent.hero_abilities?.length ? <div className="battle-opponent-hero-abilities">
                  {battleInfo.opponent.hero_abilities.map((ability) => <button type="button" className={`battle-opponent-hero-ability${ability.can_use ? ' is-ready' : ''}${ability.used_this_turn ? ' is-used' : ''}${ability.passive ? ' is-passive' : ''}`} key={ability.id} title="Удерживайте, чтобы прочитать описание" onPointerDown={() => beginHeroAbilityInspection(ability)} onPointerUp={endHeroAbilityInspection} onPointerLeave={endHeroAbilityInspection} onPointerCancel={endHeroAbilityInspection} onContextMenu={(event) => event.preventDefault()}><span>{ability.icon}</span><b>{ability.name}</b>{!ability.passive && <small>{ability.resource === 'health' ? '1 ♥' : `${ability.cost} ⚡`}</small>}</button>)}
                </div> : battleInfo.opponent.hero_ability?.enabled && <span className={`battle-opponent-hero-ability${battleInfo.opponent.hero_ability.can_use ? ' is-ready' : ''}${battleInfo.opponent.hero_ability.used_this_turn ? ' is-used' : ''}`} title="Способность героя противника: Выстрел"><span>🎯</span><b>Выстрел</b><small>1 ⚡</small></span>}
                {opponentHeroEffect && <span key={opponentHeroEffect.event_id} className={`battle-hero-effect-fx ${opponentHeroEffect.effect === 'damage' ? 'hero-effect-damage' : 'hero-effect-heal'}`}>{opponentHeroEffect.effect === 'damage' ? `−${opponentHeroEffect.amount}` : `+${opponentHeroEffect.amount}`}</span>}
                <div className="battle-avatar-wrap">{battleInfo.opponent.photo_url ? <CardMedia src={battleInfo.opponent.photo_url} mediaType={battleInfo.opponent.photo_media_type} alt="Аватар противника" draggable={false} /> : <span>♜</span>}</div>
                <div className="battle-hero-meta"><b style={{ ['--battle-name-size' as string]: getBattleNameFontSize(battleInfo.opponent.name) } as CSSProperties}>{battleInfo.opponent.name}</b><span className="battle-health">♥ <strong>{battleInfo.opponent.health}</strong>{battleInfo.opponent.max_health ? <small>/{battleInfo.opponent.max_health}</small> : null}</span></div>
              </div>
              <div className="opponent-hand-back" aria-label={`Карт в руке противника: ${battleInfo.opponent.hand_count}`}>
                {Array.from({ length: Math.min(5, battleInfo.opponent.hand_count) }, (_, index) => <div className="battle-card-back" key={index}><span>✦</span></div>)}
                <small>РУКА · {battleInfo.opponent.hand_count}</small>
              </div>
              <div className="battle-played-lane opponent-played-lane" aria-label="Карты противника на поле">
                {battleInfo.opponent_played_cards.map((card) => <article className={`battle-table-card${getRarityFrameClass(card.rarity)}${card.shield_active ? ' battle-shield-active' : ''}${card.invulnerable_active ? ' battle-invulnerable' : ''}${brokenShieldUnitIds.includes(card.unit_instance_id || '') ? ' battle-shield-break' : ''}${grantedShieldUnitIds.includes(card.unit_instance_id || '') ? ' battle-shield-granted' : ''}${summonedUnitIds.includes(card.unit_instance_id || '') ? ' battle-card-summoned' : ''}${acrobatCards.includes(card.unit_instance_id || '') ? ' battle-acrobat-dodge' : ''}${mercenaryCards.includes(card.unit_instance_id || '') ? ' battle-mercenary-trigger' : ''}${transformedCards.includes(card.unit_instance_id || '') ? ' battle-transform-trigger' : ''}${solarEnergyAnimation?.unit_ids.includes(card.unit_instance_id || '') ? ' battle-solar-boost' : ''}${journalistAnimation?.unit_ids.includes(card.unit_instance_id || '') ? ' battle-journalist-reroll' : ''}${card.mind_control_skip_active ? ' battle-mind-controlled' : ''}${soulPossessionAnimation?.target_side === 'opponent' && soulPossessionAnimation.target_unit_id === card.unit_instance_id ? ' battle-soul-possession-target' : ''}${attackTarget?.type === 'card' && (attackTarget.unitId ? attackTarget.unitId === card.unit_instance_id : attackTarget.id === card.id) ? ' attack-target-active' : ''}${heroAbilityTarget?.type === 'card' && heroAbilityTarget.unitId === card.unit_instance_id ? ' hero-ability-target-active' : ''}${heroAbilityImpact?.target_type === 'card' && heroAbilityImpact.target_side === 'opponent' && heroAbilityImpact.target_unit_id === card.unit_instance_id ? ' battle-hero-ability-hit' : ''}`} data-played-card="true" data-opponent-card={card.id} data-opponent-unit-card={card.unit_instance_id} key={card.unit_instance_id || card.id} onPointerDown={(event) => { event.preventDefault(); if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = true; fieldCardPointerRef.current = { pointerId: event.pointerId, card, x: event.clientX, y: event.clientY, canAttack: false, pointerType: event.pointerType }; }} onContextMenu={(event) => event.preventDefault()} aria-label={`Нажмите, чтобы рассмотреть ${card.title}`}>
                  <div className="battle-card-art"><CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} draggable={false} />{mindControlPendulum?.target_side === 'opponent' && mindControlPendulum.target_unit_id === card.unit_instance_id && <span key={mindControlPendulum.event_id} className="battle-hypnotic-pendulum" aria-label="Маятник контроля разума"><i className="battle-hypnotic-pendulum-swing"><b className="battle-hypnotic-pendulum-thread" /><b className="battle-hypnotic-pendulum-weight"><i /></b></i></span>}<span className="battle-card-badge battle-card-attack">⚔{card.attack}</span><span className="battle-card-badge battle-card-hp">♥{card.hp}</span>{card.invulnerable_active && <span className="battle-invulnerability-sphere" aria-label="Неуязвимость" title="Неуязвимость" />}{card.rebirth_available && <span className="battle-rebirth-status" aria-label="Возрождение доступно" title="Возрождение доступно">♻</span>}{(card.burn_remaining || 0) > 0 && <span className="battle-burn-status" title={`Ожог: осталось ходов — ${card.burn_remaining}`}><b>🔥</b><i>{card.burn_remaining}</i></span>}{card.black_lantern_event_id && <span key={card.black_lantern_event_id} className="battle-black-lantern-hand" aria-label="Возрождение Чёрных фонарей"><i className="zombie-hand-palm"><i/><i/><i/><i/><b/></i></span>}{card.mind_control_skip_active && <span className="battle-mind-control-status" title="Эта карта пропускает свой следующий ход">🧠 ХОД ПРОПУЩЕН</span>}</div>
                  <div className="battle-card-abilities">{getBattlefieldPassiveAbilityLabels(card).map((ability) => <span className={`battle-permanent-ability-label type-${ability.type}`} key={`${card.unit_instance_id || card.id}-${ability.type}`} title={ability.name}><b>{ability.icon}</b>{ability.name}</span>)}</div>
                </article>)}
              </div>
            </div>
            <div className="battle-divider"><span>✦</span><i /></div>
            <div className="battle-half player-half">
              {!battleInfo.is_spectator && battleInfo.player.hero_ability?.enabled && <button
                type="button"
                className={`battle-hero-ability-button${battleInfo.player.hero_ability.can_use && !heroAbilitySubmitting ? ' is-ready' : ''}${battleInfo.player.hero_ability.used_this_turn ? ' is-used' : ''}${heroAbilityDragging ? ' is-dragging' : ''}`}
                disabled={!battleInfo.player.hero_ability.can_use || heroAbilitySubmitting}
                title="Выстрел DC PD Officer: перетащите на любую карту или героя противника. Стоимость — 1 заряд."
                aria-label="Выстрел героя: наносит 1 урон любой выбранной цели противника, стоимость 1 заряд"
                onPointerDown={(event) => {
                  if (!battleInfo.player.hero_ability?.can_use || heroAbilitySubmitting) return;
                  event.preventDefault();
                  event.stopPropagation();
                  if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = true;
                  heroAbilityPointerRef.current = { pointerId: event.pointerId };
                  setHeroAbilityDragging(true);
                  setHeroAbilityDragPosition(toBattleLocalPointer(event.clientX, event.clientY));
                  setHeroAbilityTarget(null);
                }}
                onContextMenu={(event) => event.preventDefault()}
              >
                <span className="hero-ability-icon">🎯</span><b>Выстрел</b><span className="hero-ability-cost">1 ⚡</span>
              </button>}
              {battleInfo.player.hero_abilities?.some((ability) => ability.id !== 'dc_pd_shot') && <div className="battle-hero-ability-stack player-hero-ability-stack">
                {(battleInfo.player.hero_abilities || []).filter((ability) => ability.id !== 'dc_pd_shot').map((ability) => ability.passive ? (
                  <button type="button" className="battle-hero-ability-passive" key={ability.id} title="Удерживайте, чтобы прочитать описание" onPointerDown={() => beginHeroAbilityInspection(ability)} onPointerUp={endHeroAbilityInspection} onPointerLeave={endHeroAbilityInspection} onPointerCancel={endHeroAbilityInspection} onContextMenu={(event) => event.preventDefault()}><b>{ability.icon}</b><span>{ability.name}</span></button>
                ) : (
                  <button type="button" className={`battle-hero-ability-button hero-ability-click-button${ability.can_use && !heroAbilitySubmitting ? ' is-ready' : ''}${ability.used_this_turn ? ' is-used' : ''}`} key={ability.id} disabled={heroAbilitySubmitting || battleInfo.is_spectator} onPointerDown={() => beginHeroAbilityInspection(ability)} onPointerUp={endHeroAbilityInspection} onPointerLeave={endHeroAbilityInspection} onPointerCancel={endHeroAbilityInspection} onClick={() => { if (!heroAbilityInspectTriggeredRef.current && ability.can_use && battleInfo.is_my_turn) void submitClickHeroAbility(ability.id); heroAbilityInspectTriggeredRef.current = false; }} onContextMenu={(event) => event.preventDefault()} title="Нажмите, чтобы использовать; удерживайте, чтобы прочитать описание">
                    <span className="hero-ability-icon">{ability.icon}</span><b>{ability.name}</b><span className="hero-ability-cost">{ability.resource === 'health' ? '1 ♥' : `${ability.cost} ⚡`}</span>
                  </button>
                ))}
              </div>}
              <div className={`battle-player-hero${battleInfo.player.health <= 0 ? ' hero-shattering' : ''}${heroAbilityTarget?.type === 'hero' || (heroAbilityImpact?.target_type === 'hero' && heroAbilityImpact.target_side === 'player') ? ' hero-ability-target-active' : ''}${heroAbilityImpact?.target_type === 'hero' && heroAbilityImpact.target_side === 'player' ? ' battle-hero-ability-hit' : ''}`} data-player-hero="true">
                {playerHeroEffect && <span key={playerHeroEffect.event_id} className={`battle-hero-effect-fx ${playerHeroEffect.effect === 'damage' ? 'hero-effect-damage' : 'hero-effect-heal'}`}>{playerHeroEffect.effect === 'damage' ? `−${playerHeroEffect.amount}` : `+${playerHeroEffect.amount}`}</span>}
                <div className="battle-avatar-wrap">{battleInfo.player.photo_url ? <CardMedia src={battleInfo.player.photo_url} mediaType={battleInfo.player.photo_media_type} alt="Ваша аватарка" draggable={false} /> : <span>♜</span>}</div>
                <div className="battle-hero-meta"><b style={{ ['--battle-name-size' as string]: getBattleNameFontSize(battleInfo.player.name) } as CSSProperties}>{battleInfo.player.name}</b><span className="battle-health">♥ <strong>{battleInfo.player.health}</strong>{battleInfo.player.max_health ? <small>/{battleInfo.player.max_health}</small> : null}</span></div>
              </div>
              <div ref={playerBattleLaneRef} className={`battle-played-lane player-played-lane${draggingCardId !== null ? ' is-drop-active' : ''}`} aria-label="Ваша сторона поля боя">
                {battleInfo.played_cards.map((card) => <article className={`battle-table-card battle-own-unit${getRarityFrameClass(card.rarity)}${card.shield_active ? ' battle-shield-active' : ''}${card.invulnerable_active ? ' battle-invulnerable' : ''}${brokenShieldUnitIds.includes(card.unit_instance_id || '') ? ' battle-shield-break' : ''}${grantedShieldUnitIds.includes(card.unit_instance_id || '') ? ' battle-shield-granted' : ''}${summonedUnitIds.includes(card.unit_instance_id || '') ? ' battle-card-summoned' : ''}${acrobatCards.includes(card.unit_instance_id || '') ? ' battle-acrobat-dodge' : ''}${mercenaryCards.includes(card.unit_instance_id || '') ? ' battle-mercenary-trigger' : ''}${transformedCards.includes(card.unit_instance_id || '') ? ' battle-transform-trigger' : ''}${solarEnergyAnimation?.unit_ids.includes(card.unit_instance_id || '') ? ' battle-solar-boost' : ''}${journalistAnimation?.unit_ids.includes(card.unit_instance_id || '') ? ' battle-journalist-reroll' : ''}${card.mind_control_skip_active ? ' battle-mind-controlled' : ''}${soulPossessionAnimation?.target_side === 'player' && soulPossessionAnimation.target_unit_id === card.unit_instance_id ? ' battle-soul-possession-target' : ''}${card.can_attack && battleInfo.is_my_turn ? ' unit-can-attack' : ''}${attackingUnitId === card.unit_instance_id ? ' unit-is-attacking' : ''}${heroAbilityImpact?.target_type === 'card' && heroAbilityImpact.target_side === 'player' && heroAbilityImpact.target_unit_id === card.unit_instance_id ? ' battle-hero-ability-hit' : ''}`} data-played-card="true" data-attacker-card-id={card.id} data-attacker-unit-id={card.unit_instance_id} key={card.unit_instance_id || card.id} onPointerDown={(event) => { event.preventDefault(); if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = true; const canAttack = Boolean(!battleInfo.is_spectator && battleInfo.game_started && battleInfo.is_my_turn && card.can_attack && attackingUnitId === null && !attackAnimating); fieldCardPointerRef.current = { pointerId: event.pointerId, card, x: event.clientX, y: event.clientY, canAttack, unitId: card.unit_instance_id || undefined, pointerType: event.pointerType }; }} onContextMenu={(event) => event.preventDefault()} aria-label={`Нажмите, чтобы рассмотреть карту ${card.title}; потяните, чтобы атаковать`}>
                  <div className="battle-card-art"><CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} draggable={false} />{mindControlPendulum?.target_side === 'player' && mindControlPendulum.target_unit_id === card.unit_instance_id && <span key={mindControlPendulum.event_id} className="battle-hypnotic-pendulum" aria-label="Маятник контроля разума"><i className="battle-hypnotic-pendulum-swing"><b className="battle-hypnotic-pendulum-thread" /><b className="battle-hypnotic-pendulum-weight"><i /></b></i></span>}<span className="battle-card-badge battle-card-attack">⚔{card.attack}</span><span className="battle-card-badge battle-card-hp">♥{card.hp}</span>{card.invulnerable_active && <span className="battle-invulnerability-sphere" aria-label="Неуязвимость" title="Неуязвимость" />}{card.rebirth_available && <span className="battle-rebirth-status" aria-label="Возрождение доступно" title="Возрождение доступно">♻</span>}{(card.burn_remaining || 0) > 0 && <span className="battle-burn-status" title={`Ожог: осталось ходов — ${card.burn_remaining}`}><b>🔥</b><i>{card.burn_remaining}</i></span>}{card.black_lantern_event_id && <span key={card.black_lantern_event_id} className="battle-black-lantern-hand" aria-label="Возрождение Чёрных фонарей"><i className="zombie-hand-palm"><i/><i/><i/><i/><b/></i></span>}{card.mind_control_skip_active && <span className="battle-mind-control-status" title="Эта карта пропускает свой следующий ход">🧠 ХОД ПРОПУЩЕН</span>}</div>
                  <div className="battle-card-abilities">{getBattlefieldPassiveAbilityLabels(card).map((ability) => <span className={`battle-permanent-ability-label type-${ability.type}`} key={`${card.unit_instance_id || card.id}-${ability.type}`} title={ability.name}><b>{ability.icon}</b>{ability.name}</span>)}</div>
                </article>)}
                {draggingCardId !== null && <span className="battle-drop-hint">ОТПУСТИТЕ, ЧТОБЫ РАЗЫГРАТЬ</span>}
              </div>
              <div className="battle-hand-area">
                <div className="battle-hand-label">{battleInfo.is_spectator ? 'РУКА ИГРОКА' : 'ВАША РУКА'} <span>{battleInfo.is_spectator ? (battleInfo.player_hand_count || 0) : battleInfo.hand.length} КАРТ</span></div>
                <div className={`battle-hand-cards${battleInfo.is_spectator ? ' battle-spectator-hand' : ''}`}>
                  {battleInfo.is_spectator ? Array.from({ length: Math.min(5, battleInfo.player_hand_count || 0) }, (_, index) => <div className="battle-card-back spectator-card-back" key={index}><span>✦</span></div>) : battleInfo.hand.map((card, index) => <article
                    className={`battle-hand-card${getRarityFrameClass(card.rarity)}${drawnHandKeys.includes(getHandInstanceKey(card, index)) ? ' battle-card-draw-in' : ''}${draggingHandKey === getHandInstanceKey(card, index) ? ' is-being-dragged' : ''}`} key={getHandInstanceKey(card, index)}
                    style={{ zIndex: index + 1, transform: `translateX(calc(-50% + ${(index - (battleInfo.hand.length - 1) / 2) * 70}px)) translateY(calc(30% + 14px)) rotate(${(index - (battleInfo.hand.length - 1) / 2) * 7}deg)` } as CSSProperties}
                    onPointerDown={(event) => {
                      const needsSummonSlot = card.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === 'summon') || false;
                      const hasSoulPossession = card.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === 'on_play_soul_possession') || false;
                      const requiredSlots = hasSoulPossession ? (needsSummonSlot ? 1 : 0) : (needsSummonSlot ? 2 : 1);
                      const canPlay = battleInfo.game_started && battleInfo.is_my_turn && battleInfo.charges >= card.value && battleInfo.played_cards.length + requiredSlots <= 5 && (!hasSoulPossession || battleInfo.played_cards.length > 0) && !playingCard && !pendingPlay;
                      event.preventDefault();
                      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = true;
                      try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* pointer capture is optional */ }
                      if (handPressTimerRef.current !== null) window.clearTimeout(handPressTimerRef.current);
                      handPointerRef.current = { pointerId: event.pointerId, card, handKey: getHandInstanceKey(card, index), x: event.clientX, y: event.clientY, canPlay };
                    }}
                    onPointerMove={(event) => {
                      const pending = handPointerRef.current;
                      if (!pending || pending.pointerId !== event.pointerId) return;
                      if (Math.hypot(event.clientX - pending.x, event.clientY - pending.y) > 12) {
                        if (handPressTimerRef.current !== null) window.clearTimeout(handPressTimerRef.current);
                        handPressTimerRef.current = null;
                        handPointerRef.current = null;
                        setPreviewCard(null);
                        if (pending.canPlay) { setDraggingCardId(pending.card.id); setDraggingHandKey(pending.handKey); setDragPosition(toBattleLocalPointer(event.clientX, event.clientY)); }
                      }
                    }}
                    onPointerUp={(event) => {
                      const pending = handPointerRef.current?.pointerId === event.pointerId ? handPointerRef.current : null;
                      if (pending) {
                        handPointerRef.current = null;
                        setPreviewCard(pending.card);
                      }
                      if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false;
                      if (handPressTimerRef.current !== null) window.clearTimeout(handPressTimerRef.current);
                      handPressTimerRef.current = null;
                    }}
                    onPointerCancel={(event) => { handPointerRef.current = null; if (event.pointerType === 'mouse') suppressBattleHoverPreviewRef.current = false; if (handPressTimerRef.current !== null) window.clearTimeout(handPressTimerRef.current); handPressTimerRef.current = null; }}
                    onContextMenu={(event) => event.preventDefault()}
                    aria-label={`Просмотр карты ${card.title}`}
                  >
                    <div className="battle-card-art">
                      {card.image_url ? (isVideoCardMedia(card.image_url, card.media_type)
                        ? <CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} draggable={false} />
                        : <img src={card.image_url} alt={card.title} loading="eager" decoding="async" fetchPriority="high" draggable={false} onError={(event) => {
                          const image = event.currentTarget;
                          const retries = Number(image.dataset.retryCount || '0');
                          if (retries < 2) {
                            image.dataset.retryCount = String(retries + 1);
                            window.setTimeout(() => {
                              const separator = image.src.includes('?') ? '&' : '?';
                              image.src = `${image.src}${separator}image_retry=${retries + 1}`;
                            }, 300 * (retries + 1));
                          }
                        }} />) : <div className="battle-card-placeholder">✦</div>}
                      
                      <span className="battle-card-badge battle-card-cost">⚡{card.value}</span>
                    </div>
                  </article>)}
                </div>
              </div>
              <div className="battle-resources"><div className={`battle-charges${chargesPulsing ? ' battle-charges-pulse' : ''}`}><span>⚡</span><b>{battleInfo.charges}/{battleInfo.max_charges}</b></div><div className="battle-deck-stack"><div className="battle-deck-art"><span>✦</span></div><b>{battleInfo.deck_remaining}</b></div></div>
            </div>
          </div>
          {draggingCardId !== null && dragPosition && (() => {
            const draggedCard = battleInfo.hand.find((item, index) => getHandInstanceKey(item, index) === draggingHandKey) || battleInfo.hand.find((item) => item.id === draggingCardId);
            return draggedCard ? <div className={`battle-drag-ghost${getRarityFrameClass(draggedCard.rarity)}`} style={{ left: dragPosition.x, top: dragPosition.y }}>
              <div className="battle-card-art"><CardMedia src={draggedCard.image_url} mediaType={draggedCard.media_type} draggable={false} /><span className="battle-card-badge battle-card-cost">⚡{draggedCard.value}</span></div>
            </div> : null;
          })()}
          {heroAbilityDragging && heroAbilityDragPosition && <div className={`battle-hero-ability-drag-ghost${heroAbilityTarget ? ' has-target' : ''}`} style={{ left: heroAbilityDragPosition.x, top: heroAbilityDragPosition.y }} aria-hidden="true">🎯</div>}
          {destroyedCards.map(({ card, side, unitId }) => <div className={`battle-destroyed-card ${side}${getRarityFrameClass(card.rarity)}`} key={`${side}-${unitId}`}><div className="battle-card-art"><CardMedia src={card.image_url} mediaType={card.media_type} draggable={false} /><span className="battle-card-badge battle-card-attack">⚔{card.attack}</span><span className="battle-card-badge battle-card-hp">♥0</span></div></div>)}
          {attackFlight && <div className={`battle-attack-flight${getRarityFrameClass(attackFlight.card.rarity)}`} style={{ left: attackFlight.x, top: attackFlight.y, ['--attack-dx' as string]: `${attackFlight.dx}px`, ['--attack-dy' as string]: `${attackFlight.dy}px` } as CSSProperties}><div className="battle-card-art"><CardMedia src={attackFlight.card.image_url} mediaType={attackFlight.card.media_type} draggable={false} /><span className="battle-card-badge battle-card-attack">⚔{attackFlight.card.attack}</span><span className="battle-card-badge battle-card-hp">♥{attackFlight.card.hp}</span></div></div>}
          {attackingUnitId !== null && dragPosition && (() => { const card = battleInfo.played_cards.find((item) => item.unit_instance_id === attackingUnitId); return card ? <><div className={`battle-attack-ghost${getRarityFrameClass(card.rarity)}`} style={{ left: dragPosition.x, top: dragPosition.y }}><div className="battle-card-art"><CardMedia src={card.image_url} mediaType={card.media_type} draggable={false} /><span className="battle-card-badge battle-card-attack">⚔{card.attack}</span><span className="battle-card-badge battle-card-hp">♥{card.hp}</span></div></div><div className="battle-attack-instruction">ОТПУСТИТЕ НА ЦЕЛИ ДЛЯ АТАКИ</div></> : null; })()}
          {gameResult && <div className="battle-result-overlay" role="dialog" aria-modal="true"><div className="battle-result-panel"><strong>{gameResult === 'win' ? 'ПОБЕДА' : 'ПОРАЖЕНИЕ'}</strong><button type="button" className="match-primary-button" onClick={() => void finishMatchTest()}>ВЫХОД В ГЛАВНОЕ МЕНЮ</button></div></div>}
          {!battleInfo.game_started && <div className="battle-start-wait" role="status"><div className="battle-start-wait-icon">⚔</div><b>ОЖИДАНИЕ СОПЕРНИКА</b><span>{battleInfo.both_players_ready ? 'Синхронизируем начало матча…' : 'Поле боя загружено. Ждём подключения второго игрока…'}</span><i className="battle-start-wait-dots"><em /><em /><em /></i></div>}
          {dischargeAnimation && <div className="battle-discharge-animation" key={dischargeAnimation.event_id} aria-live="polite"><span>⚡</span><strong>РАЗРЯД!</strong><small>−1 К МАКСИМУМУ ЗАРЯДОВ НА СЛЕДУЮЩЕМ ХОДУ</small></div>}
          {fatigueDamage && <div className="battle-fatigue-animation" key={fatigueDamage.event_id} aria-live="polite"><span className="battle-fatigue-icon">☠</span><strong>−{fatigueDamage.damage}</strong><small>УРОН ОТ УСТАЛОСТИ</small></div>}
          {burnedCard && <div className="battle-burn-animation" key={battleInfo.last_burned_card?.event_id || burnedCard.id} aria-hidden="true">
            <div className={`battle-burn-card${getRarityFrameClass(burnedCard.rarity)}`}><div className="battle-card-art"><CardMedia src={burnedCard.image_url} mediaType={burnedCard.media_type} draggable={false} /><span className="battle-card-badge battle-card-cost">⚡{burnedCard.value}</span><span className="battle-card-badge battle-card-attack">⚔{burnedCard.attack}</span><span className="battle-card-badge battle-card-hp">♥{burnedCard.hp}</span></div></div>
            <span className="battle-burn-label">СЖИГАНИЕ КАРТЫ</span>
          </div>}
          {firstTurnNotice && <div role="status" style={{ position: 'absolute', top: '12%', left: '50%', transform: 'translateX(-50%)', zIndex: 30, padding: '10px 18px', borderRadius: 12, background: 'rgba(20, 24, 36, .94)', color: '#fff', fontWeight: 700, boxShadow: '0 6px 24px rgba(0,0,0,.35)', whiteSpace: 'nowrap' }}>{firstTurnNotice}</div>}
          {pendingPlay && <div className="battle-ability-target-overlay" role="dialog" aria-modal="true" aria-label={pendingPlay.targetKind === 'ally' ? 'Выбор союзной карты для Щита' : pendingPlay.targetKind === 'soul_possession' ? 'Выбор союзной карты для Вселения души' : pendingPlay.targetKind === 'enemy' ? 'Выбор карты противника для Ожога' : pendingPlay.targetKind === 'mind_control' ? 'Выбор карты противника для Контроля разума' : 'Выбор карты для копирования'}>
            <div className="battle-ability-target-panel">
              <strong>{pendingPlay.targetKind === 'ally' ? 'КОМУ ДАТЬ ЩИТ?' : pendingPlay.targetKind === 'soul_possession' ? 'В КОГО ВСЕЛИТЬ ДУШУ?' : pendingPlay.targetKind === 'enemy' ? 'КОГО ПОДЖЕЧЬ?' : pendingPlay.targetKind === 'mind_control' ? 'КЕМ УПРАВЛЯТЬ?' : 'КОГО СКОПИРОВАТЬ?'}</strong>
              <p>{pendingPlay.targetKind === 'ally' ? 'Выберите союзную карту, которая получит Щит.' : pendingPlay.targetKind === 'soul_possession' ? 'Выберите союзную карту. Она получит атаку, здоровье и постоянные способности разыгрываемой карты; сама карта исчезнет.' : pendingPlay.targetKind === 'enemy' ? 'Выберите карту противника. Она будет получать 1 урон в начале двух следующих своих ходов.' : pendingPlay.targetKind === 'mind_control' ? 'Выберите карту противника. В свой следующий ход она не сможет атаковать и пропустит его.' : 'Выберите любую карту на поле боя — разыгранная карта станет её копией.'}</p>
              <div className="battle-ability-target-grid">
                {pendingPlay.targetKind === 'ally' ? <>
                  {(() => {
                    const candidate = battleInfo.hand.find((item) => item.id === pendingPlay.cardId);
                    return candidate && !candidate.effects?.some((effect) => effect.enabled !== false && String(effect.type).toLowerCase() === 'on_play_soul_possession') ? <button type="button" className={`battle-ability-target-card battle-ability-target-self${getRarityFrameClass(candidate.rarity)}`} onClick={() => choosePendingTarget('self')}>
                      {candidate.image_url ? <CardMedia src={candidate.image_url} mediaType={candidate.media_type} /> : <span>✦</span>}
                      <b>{candidate.title}</b><small>НОВАЯ КАРТА</small>
                    </button> : null;
                  })()}
                  {battleInfo.played_cards.map((ally) => <button type="button" className={`battle-ability-target-card${getRarityFrameClass(ally.rarity)}`} key={ally.unit_instance_id || `${ally.id}-${ally.title}`} onClick={() => choosePendingTarget(ally.unit_instance_id || '')} disabled={!ally.unit_instance_id}>
                    {ally.image_url ? <CardMedia src={ally.image_url} mediaType={ally.media_type} /> : <span>✦</span>}
                    <b>{ally.title}</b><small>⚔{ally.attack} · ♥{ally.hp}</small>
                  </button>)}
                </> : pendingPlay.targetKind === 'soul_possession' ? battleInfo.played_cards.map((ally) => <button type="button" className={`battle-ability-target-card${getRarityFrameClass(ally.rarity)}`} key={`soul-${ally.unit_instance_id || ally.id}`} onClick={() => choosePendingTarget(ally.unit_instance_id || '')} disabled={!ally.unit_instance_id}>
                  {ally.image_url ? <CardMedia src={ally.image_url} mediaType={ally.media_type} /> : <span>✦</span>}
                  <b>{ally.title}</b><small>⚔{ally.attack} · ♥{ally.hp}</small>
                </button>) : (pendingPlay.targetKind === 'enemy' || pendingPlay.targetKind === 'mind_control') ? battleInfo.opponent_played_cards.map((enemy) => <button type="button" className={`battle-ability-target-card battle-ability-target-enemy${getRarityFrameClass(enemy.rarity)}`} key={enemy.unit_instance_id || `${enemy.id}-${enemy.title}`} onClick={() => choosePendingTarget(enemy.unit_instance_id || '')} disabled={!enemy.unit_instance_id}>
                  {enemy.image_url ? <CardMedia src={enemy.image_url} mediaType={enemy.media_type} /> : <span>✦</span>}
                  <b>{enemy.title}</b><small>⚔{enemy.attack} · ♥{enemy.hp}</small>
                </button>) : <>
                  {battleInfo.played_cards.length > 0 && <div className="battle-copy-target-side-label">ВАШИ КАРТЫ</div>}
                  {battleInfo.played_cards.map((ally) => <button type="button" className={`battle-ability-target-card${getRarityFrameClass(ally.rarity)}`} key={`copy-ally-${ally.unit_instance_id || ally.id}`} onClick={() => choosePendingTarget(ally.unit_instance_id || '', 'ally')} disabled={!ally.unit_instance_id}>
                    {ally.image_url ? <CardMedia src={ally.image_url} mediaType={ally.media_type} /> : <span>✦</span>}
                    <b>{ally.title}</b><small>⚔{ally.attack} · ♥{ally.hp}</small>
                  </button>)}
                  {battleInfo.opponent_played_cards.length > 0 && <div className="battle-copy-target-side-label">КАРТЫ ПРОТИВНИКА</div>}
                  {battleInfo.opponent_played_cards.map((enemy) => <button type="button" className={`battle-ability-target-card battle-ability-target-enemy${getRarityFrameClass(enemy.rarity)}`} key={`copy-enemy-${enemy.unit_instance_id || enemy.id}`} onClick={() => choosePendingTarget(enemy.unit_instance_id || '', 'enemy')} disabled={!enemy.unit_instance_id}>
                    {enemy.image_url ? <CardMedia src={enemy.image_url} mediaType={enemy.media_type} /> : <span>✦</span>}
                    <b>{enemy.title}</b><small>⚔{enemy.attack} · ♥{enemy.hp}</small>
                  </button>)}
                </>}
              </div>
              <button type="button" className="battle-ability-target-cancel" onClick={() => setPendingPlay(null)}>ОТМЕНА</button>
            </div>
          </div>}
          <div className="battle-test-finish-wrap">
            {battleInfo.is_spectator
              ? <button type="button" className="battle-test-finish-button spectator-leave-button" onClick={leaveSpectator}>← К СПИСКУ МАТЧЕЙ</button>
              : <button type="button" className="battle-test-finish-button" onClick={finishMatchTest}>Завершить тест</button>}
          </div>
          <div className={`battle-turn-status${battleInfo.is_my_turn ? ' is-my-turn' : ''}`}>{battleInfo.is_spectator ? `НАБЛЮДЕНИЕ · ХОД: ${battleInfo.turn_player_name}` : !battleInfo.game_started ? 'ОЖИДАНИЕ СТАРТА' : battleInfo.is_my_turn ? 'ВАШ ХОД' : `ХОД: ${battleInfo.turn_player_name}`}</div>
          {!battleInfo.is_spectator && <div className="battle-turn-controls">
            <button type="button" className="battle-end-turn-button" onClick={() => void endBattleTurn()} disabled={!battleInfo.game_started || !battleInfo.is_my_turn || turnSubmitting} aria-label={turnSubmitting ? 'Передача хода' : 'Закончить ход'} title={turnSubmitting ? 'Передача хода' : 'Закончить ход'}>
              <b className="battle-turn-timer" style={{ color: `hsl(${Math.max(0, turnSeconds >= (battleInfo.turn_duration_seconds || 60) / 2 ? 55 + ((turnSeconds - (battleInfo.turn_duration_seconds || 60) / 2) / ((battleInfo.turn_duration_seconds || 60) / 2)) * 65 : ((turnSeconds - 10) / Math.max(1, ((battleInfo.turn_duration_seconds || 60) / 2) - 10)) * 55)}, 82%, 58%)` }}>{battleInfo.game_started ? `${Math.floor(turnSeconds / 60)}:${String(turnSeconds % 60).padStart(2, '0')}` : '—:—'}</b>
              <span className="battle-hourglass" aria-hidden="true">⌛</span>
            </button>
          </div>}
          {spectatorFinished && battleInfo.is_spectator && <div className="battle-spectator-finished" role="status">МАТЧ ЗАВЕРШЁН</div>}
          {inspectedHeroAbility && <div className="hero-ability-inspection-tooltip" role="status" aria-live="polite">
            <div className="hero-ability-inspection-icon">{inspectedHeroAbility.icon}</div>
            <h3>{inspectedHeroAbility.name}</h3>
            <span className="hero-ability-inspection-kind">{inspectedHeroAbility.kind || (inspectedHeroAbility.passive ? 'ПАССИВНАЯ СПОСОБНОСТЬ' : `АКТИВНАЯ · ${inspectedHeroAbility.cost} ⚡`)}</span>
            <p>{inspectedHeroAbility.description}</p>
          </div>}
          {previewCard && <div className="card-modal-backdrop battle-card-inspection-backdrop" role="presentation">
            <section className={`card-modal battle-card-inspection${getRarityFrameClass(previewCard.rarity)}`} role="dialog" aria-modal="true" aria-label={`Карта ${previewCard.title}`} onClick={(event) => event.stopPropagation()}>
              <button className="card-modal-close" type="button" onClick={() => setPreviewCard(null)} aria-label="Закрыть подробный просмотр">×</button>
              <div className="card-modal-artwork">
                {previewCard.image_url ? <CardMedia src={previewCard.image_url} mediaType={previewCard.media_type} alt={previewCard.title} draggable={false} /> : <div className="battle-card-placeholder">✦</div>}
                <div className="card-stat-badge card-stat-cost"><span>⚡</span><b>{previewCard.value}</b></div>
                <div className="card-stat-badge card-stat-attack"><span>⚔</span><b>{previewCard.attack}</b></div>
                <div className="card-stat-badge card-stat-health"><span>♥</span><b>{previewCard.hp}</b></div>
                <h2 className="card-modal-title">{previewCard.title}</h2>
                <div className="card-modal-ability-panel">
                  {getCardAbilityDescriptions(previewCard.effects).length > 0 ? getCardAbilityDescriptions(previewCard.effects).map((ability) => (
                    <button
                      type="button"
                      className={`card-modal-ability-row battle-card-ability-inspect ability-${ability.type}`}
                      key={`${previewCard.id}-${ability.name}`}
                      title="Удерживайте, чтобы прочитать подробное описание"
                      onPointerDown={(event) => {
                        event.preventDefault();
                        const definition = ABILITY_DICTIONARY.find((item) => item.type === ability.type);
                        const descriptionParts = [
                          definition?.description || ability.description,
                          (ability.type === 'inspiration' || ability.type === 'summon' || ability.type === 'hero_resistance') ? ability.description : '',
                          definition?.timing,
                        ].filter((part, index, parts) => Boolean(part) && parts.indexOf(part) === index);
                        beginHeroAbilityInspection({
                          name: ability.name,
                          icon: ability.icon,
                          description: descriptionParts.join('\n\n') || ability.description,
                          kind: 'ПОДРОБНОЕ ОПИСАНИЕ СПОСОБНОСТИ',
                        });
                      }}
                      onPointerUp={endCardAbilityInspection}
                      onPointerLeave={endCardAbilityInspection}
                      onPointerCancel={endCardAbilityInspection}
                      onContextMenu={(event) => event.preventDefault()}
                      aria-label={`Удерживайте, чтобы прочитать описание способности ${ability.name}`}
                    ><b>{ability.icon} {ability.name}</b></button>
                  )) : <span className="card-modal-no-ability">Нет способностей</span>}
                </div>
              </div>
            </section>
          </div>}
        </section>
      )}

      {screen.status === 'ready' && view === 'collection' && (
        <section className="collection-screen">
          <div className="collection-heading">
            <button className="back-button" onClick={() => setView('home')} type="button">← В меню</button>
            <p className="eyebrow">АРХИВ КОЛЛЕКЦИОНЕРА</p>
            <h1>Моя коллекция</h1>
            <p className="collection-subtitle">Карточек доступно для игры: <b>{collectionLoading ? '…' : availableGameCardCount}</b></p>
          </div>

          {collectionLoading && <div className="collection-message">Загружаем архив карточек…</div>}
          {collectionError && <div className="collection-message collection-error">{collectionError}<button type="button" onClick={openCollection}>Повторить</button></div>}
          {!collectionLoading && !collectionError && (
            <div className="collection-layout">
              <div className="collection-content">
                {visibleCards.length === 0 ? <div className="empty-collection">Нет карт, подходящих под выбранные фильтры.</div> : (
                  <div className="cards-grid collection-list-grid">
                    {pageCards.map((card) => (
                      <article className={`collection-card-item collection-list-item ${getRarityFrameClass(card.rarity)} ${card.count === 0 ? 'not-owned' : 'owned'} ${card.stats_available && !card.unavailable ? 'card-expandable' : ''}`} key={card.id}>
                        <button
                          className="card-artwork card-artwork-button"
                          type="button"
                          disabled={!card.stats_available || card.unavailable}
                          onClick={() => setSelectedCard(card)}
                          aria-label={card.stats_available ? `Увеличить карточку ${card.title}` : `Карточка ${card.title} недоступна`}
                        >
                          {card.unavailable || !card.stats_available ? (
                            <span className="card-unavailable">Недоступно</span>
                          ) : card.image_url ? (card.media_type === 'animation' && (card.image_url.startsWith('/api/cards/') || /\.(mp4|webm|mov)(\?|$)/i.test(card.image_url)) ? (
                            <video src={card.image_url} autoPlay muted loop playsInline preload="none" />
                          ) : <CardMedia src={card.image_url} mediaType={card.media_type} alt={card.title} />) : <span className="card-unavailable">Недоступно</span>}
                          <span className="card-id">#{card.id}</span>
                        </button>
                        <div className="collection-card-copy">
                          <div className="card-title" title={card.title}>{card.title}</div>
                          <div className="card-rarity">{card.rarity}</div>
                        </div>
                        {card.count > 0 && card.stats_available && !card.unavailable && card.rarity.toLowerCase() !== 'highlight' ? (
                          <div className="card-deck-controls">
                            <span>В колоде: {deckCountFor(card.id)}/1</span>
                            <button type="button" disabled={deckIds.length >= 15 || deckCountFor(card.id) >= 1} onClick={() => addCardToDeck(card)} aria-label={`Добавить ${card.title} в колоду`}>+</button>
                          </div>
                        ) : <div className="collection-card-status">{card.count > 0 ? `В архиве: ${card.count}` : 'Не получена'}</div>}
                      </article>
                    ))}
                  </div>
                )}
              </div>

              <aside className="collection-sidebar">
                <button className="collection-sort-button" type="button" onClick={() => setSortModalOpen(true)}>
                  <span aria-hidden="true">☷</span> Сортировка
                </button>
                <div className="deck-builder">
                  <div className="deck-builder-heading"><span>МОЯ КОЛОДА</span><span className="deck-average-cost" title="Средняя стоимость карт в колоде" aria-label={`Средняя стоимость колоды: ${deckAverageCost.toFixed(1)} зарядов`}>⚡{deckAverageCost.toFixed(1)}</span><b>{deckIds.length}/15</b></div>
                  <div className="deck-progress"><span style={{ width: `${Math.min(100, deckIds.length / 15 * 100)}%` }} /></div>
                  <div className="collection-pagination deck-pagination">
                    <button type="button" onClick={() => setPage((current) => Math.max(0, current - 1))} disabled={page === 0 || visibleCards.length === 0} aria-label="Предыдущая страница">←</button>
                    <span>Страница <b>{page + 1}</b> из <b>{pageCount}</b></span>
                    <button type="button" onClick={() => setPage((current) => Math.min(pageCount - 1, current + 1))} disabled={page >= pageCount - 1 || visibleCards.length === 0} aria-label="Следующая страница">→</button>
                  </div>
                  <div className="deck-slots">
                    {Array.from({ length: 15 }, (_, index) => {
                      const cardId = deckIds[index];
                      const deckCard = cards.find((item) => item.id === cardId);
                      return <div className={`deck-slot ${cardId !== undefined ? 'filled' : ''}`} key={index}>
                        <span className="deck-slot-number">{index + 1}.</span>
                        <span className="deck-slot-name" title={deckCard?.title || 'Пустой слот'}>{deckCard ? deckCard.title : 'Пустой слот'}</span>
                        {cardId !== undefined && <button type="button" onClick={() => removeDeckCard(index)} aria-label={`Убрать ${deckCard?.title || 'карту'}`}>×</button>}
                      </div>;
                    })}
                  </div>
                  <button className="deck-save-button" type="button" disabled={deckIds.length !== 15 || deckSaving} onClick={saveDeck}>{deckSaving ? 'Сохраняем…' : 'Сохранить колоду'}</button>
                  {deckNotice && <p className="deck-notice">{deckNotice}</p>}
                </div>
              </aside>
            </div>
          )}
        </section>
      )}

      {sortModalOpen && view === 'collection' && (
        <div className="sort-modal-backdrop" role="presentation" onClick={() => setSortModalOpen(false)}>
          <section className="sort-modal" role="dialog" aria-modal="true" aria-label="Настройки сортировки" onClick={(event) => event.stopPropagation()}>
            <button className="sort-modal-close" type="button" onClick={() => setSortModalOpen(false)} aria-label="Закрыть">×</button>
            <p className="eyebrow">АРХИВ КОЛЛЕКЦИОНЕРА</p>
            <h2>Сортировка и фильтры</h2>
            <label className="sort-modal-field" htmlFor="sort-cards">Порядок карточек
              <select id="sort-cards" value={sortMode} onChange={(event) => { setSortMode(event.target.value as typeof sortMode); setPage(0); }}>
                <option value="id">По ID карточки</option><option value="cost-asc">По стоимости ↑</option><option value="cost-desc">По стоимости ↓</option><option value="rarity-asc">По редкости ↑</option><option value="rarity-desc">По редкости ↓</option>
              </select>
            </label>
            <label className="sort-modal-field" htmlFor="rarity-filter">Редкость
              <select id="rarity-filter" value={rarityFilter} onChange={(event) => { setRarityFilter(event.target.value); setPage(0); }}>
                <option>Все редкости</option>{rarities.map((rarity) => <option key={rarity}>{rarity}</option>)}
              </select>
            </label>
            <label className="sort-modal-field" htmlFor="cost-filter">Стоимость карты
              <select id="cost-filter" value={costFilter} onChange={(event) => { setCostFilter(event.target.value); setPage(0); }}>
                <option value="all">Любая стоимость</option>
                {availableCardCosts.map((cost) => <option key={cost} value={String(cost)}>{cost} {cost === 1 ? 'заряд' : cost >= 2 && cost <= 4 ? 'заряда' : 'зарядов'}</option>)}
              </select>
            </label>
            <label className="deck-eligible-toggle sort-modal-toggle">
              <span className="deck-eligible-copy"><b>Только доступные</b><small>Есть у вас и подходят для колоды</small></span>
              <input type="checkbox" checked={onlyDeckEligible} onChange={(event) => { setOnlyDeckEligible(event.target.checked); setPage(0); }} aria-label="Показывать только карты, доступные для добавления в колоду" />
              <span className="deck-eligible-switch" aria-hidden="true" />
            </label>
            <button className="sort-modal-apply" type="button" onClick={() => setSortModalOpen(false)}>Применить</button>
          </section>
        </div>
      )}

      {searchOpen && (
        <div className="match-modal-backdrop" role="presentation">
          <section className="match-modal" role="dialog" aria-modal="true" aria-label="Поиск игры">
            <button className="match-modal-close" type="button" onClick={matchStatus === 'matched' ? finishMatchTest : cancelGameSearch} aria-label="Закрыть">×</button>
            <p className="eyebrow">АРЕНА · ТЕСТ МАТЧМЕЙКИНГА</p>
            {matchStatus === 'searching' ? <>
              <div className="match-search-emblem">⚔</div>
              <h2>Поиск противника</h2>
              <p className="match-modal-copy">Ищем другого игрока, который тоже ожидает матч.</p>
              <div className="match-timer">{String(Math.floor(searchSeconds / 60)).padStart(2, '0')}:{String(searchSeconds % 60).padStart(2, '0')}</div>
              <div className="match-search-dots"><span /><span /><span /></div>
              {matchError && <p className="match-error">{matchError}</p>}
              <button className="match-secondary-button" type="button" onClick={cancelGameSearch}>Отменить поиск</button>
            </> : <>
              <div className="match-found-icon">✓</div>
              <h2>Матч найден</h2>
              <p className="match-modal-copy">Ваш противник:</p>
              <div className="match-opponent">{opponentName}</div>
              <p className="match-test-note">Перемещаем игроков на поле боя…</p>
              {matchError && <p className="match-error">{matchError}</p>}
              <button className="match-primary-button" type="button" onClick={finishMatchTest}>Завершить тест</button>
            </>}
          </section>
        </div>
      )}

      {deckMessage && (
        <div className="card-modal-backdrop deck-alert-backdrop" role="presentation" onClick={() => setDeckMessage('')}>
          <section className="deck-alert-modal" role="alertdialog" aria-modal="true" aria-label="Колода не готова" onClick={(event) => event.stopPropagation()}>
            <button className="card-modal-close" type="button" onClick={() => setDeckMessage('')} aria-label="Закрыть">×</button>
            <div className="deck-alert-icon">!</div>
            <h2>Колода не готова</h2>
            <p>{deckMessage}</p>
            <button className="match-primary-button" type="button" onClick={() => { setDeckMessage(''); if (view === 'home') void openCollection(); }}>Понятно</button>
          </section>
        </div>
      )}

      {deckAlert.length > 0 && (
        <div className="card-modal-backdrop deck-alert-backdrop" role="presentation" onClick={() => setDeckAlert([])}>
          <section className="deck-alert-modal" role="alertdialog" aria-modal="true" aria-label="Проблема с колодой" onClick={(event) => event.stopPropagation()}>
            <button className="card-modal-close" type="button" onClick={() => setDeckAlert([])} aria-label="Закрыть">×</button>
            <div className="deck-alert-icon">!</div>
            <h2>Невозможно собрать колоду</h2>
            <p>Невозможно собрать колоду, отсутствуют карты:</p>
            <ul>{deckAlert.map((name, index) => <li key={`${name}-${index}`}>{name}</li>)}</ul>
            <button className="match-primary-button" type="button" onClick={() => setDeckAlert([])}>Понятно</button>
          </section>
        </div>
      )}

      {inspectedHeroAbility && view !== 'battle' && <div className="hero-ability-inspection-tooltip" role="status" aria-live="polite">
        <div className="hero-ability-inspection-icon">{inspectedHeroAbility.icon}</div>
        <h3>{inspectedHeroAbility.name}</h3>
        <span className="hero-ability-inspection-kind">{inspectedHeroAbility.kind || (inspectedHeroAbility.passive ? 'ПАССИВНАЯ СПОСОБНОСТЬ' : `АКТИВНАЯ · ${inspectedHeroAbility.cost} ⚡`)}</span>
        <p>{inspectedHeroAbility.description}</p>
      </div>}

      {selectedCard && (
        <div className="card-modal-backdrop battle-card-inspection-backdrop" role="presentation" onClick={() => { setSelectedCard(null); endHeroAbilityInspection(); }}>
          <section className={`card-modal battle-card-inspection${getRarityFrameClass(selectedCard.rarity)}`} role="dialog" aria-modal="true" aria-label={`Карта ${selectedCard.title}`} onClick={(event) => event.stopPropagation()}>
            <button className="card-modal-close" type="button" onClick={() => { setSelectedCard(null); endHeroAbilityInspection(); }} aria-label="Закрыть подробный просмотр">×</button>
            <div className="card-modal-artwork">
              {selectedCard.media_type === 'animation' && (selectedCard.image_url.startsWith('/api/cards/') || /\.(mp4|webm|mov)(\?|$)/i.test(selectedCard.image_url)) ? (
                <video src={selectedCard.image_url} autoPlay muted loop playsInline />
              ) : <CardMedia src={selectedCard.image_url} mediaType={selectedCard.media_type} alt={selectedCard.title} draggable={false} />}
              {selectedCard.value !== undefined && <div className="card-stat-badge card-stat-cost"><span>⚡</span><b>{selectedCard.value}</b></div>}
              {selectedCard.attack !== undefined && <div className="card-stat-badge card-stat-attack"><span>⚔</span><b>{selectedCard.attack}</b></div>}
              {selectedCard.hp !== undefined && <div className="card-stat-badge card-stat-health"><span>♥</span><b>{selectedCard.hp}</b></div>}
              <h2 className="card-modal-title">{selectedCard.title}</h2>
              <div className="card-modal-ability-panel">
                {getCardAbilityDescriptions(selectedCard.effects).length > 0 ? getCardAbilityDescriptions(selectedCard.effects).map((ability) => (
                  <button
                    type="button"
                    className={`card-modal-ability-row battle-card-ability-inspect ability-${ability.type}`}
                    key={`${selectedCard.id}-${ability.name}`}
                    title="Удерживайте, чтобы прочитать подробное описание"
                    onPointerDown={(event) => {
                      event.preventDefault();
                      const definition = ABILITY_DICTIONARY.find((item) => item.type === ability.type);
                      const descriptionParts = [
                        definition?.description || ability.description,
                        (ability.type === 'inspiration' || ability.type === 'summon' || ability.type === 'hero_resistance') ? ability.description : '',
                        definition?.timing,
                      ].filter((part, index, parts) => Boolean(part) && parts.indexOf(part) === index);
                      beginHeroAbilityInspection({
                        name: ability.name,
                        icon: ability.icon,
                        description: descriptionParts.join('\n\n') || ability.description,
                        kind: 'ПОДРОБНОЕ ОПИСАНИЕ СПОСОБНОСТИ',
                      });
                    }}
                    onPointerUp={endCardAbilityInspection}
                    onPointerLeave={endCardAbilityInspection}
                    onPointerCancel={endCardAbilityInspection}
                    onContextMenu={(event) => event.preventDefault()}
                    aria-label={`Удерживайте, чтобы прочитать описание способности ${ability.name}`}
                  ><b>{ability.icon} {ability.name}</b></button>
                )) : <span className="card-modal-no-ability">Нет способностей</span>}
              </div>
            </div>
          </section>
        </div>
      )}

      {landscapeGateVisible && (
        <div className="landscape-launch-gate" role="dialog" aria-modal="true" aria-label="Горизонтальный режим">
          <div className="landscape-launch-panel">
            <div className="landscape-launch-icon">↔</div>
            <p className="eyebrow">DETECTIVE CARDS</p>
            <h1>Горизонтальный режим</h1>
            <p>{landscapeGateMessage || 'Для игры нужен горизонтальный экран.'}</p>
            <button type="button" className="match-primary-button" onClick={() => void launchLandscapeMode()}>Включить горизонтальный режим</button>
          </div>
        </div>
      )}
    </main>
  );
}
