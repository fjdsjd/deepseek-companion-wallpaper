import test from 'node:test';
import assert from 'node:assert/strict';
import { IdleEasterEgg, idleEasterEggAllowed } from '../src/idle-easter-egg.mjs';

test('surprise waits 3–7 idle minutes, stays 6–9 seconds, then schedules a new full cooldown', () => {
  for (const [random, delay, duration] of [
    [0, 180000, 6000],
    [1, 420000, 9000],
  ]) {
    const egg = new IdleEasterEgg(() => random);
    assert.equal(egg.step(1000, true), false);
    assert.equal(egg.step(1000 + delay - 1, true), false);
    assert.equal(egg.step(1000 + delay, true), true);
    assert.equal(egg.step(1000 + delay + duration - 1, true), true);
    assert.equal(egg.step(1000 + delay + duration, true), false);
    assert.equal(egg.snapshot(1000 + delay + duration).nextInMs, delay);
  }
});

test('touch or another activity cancels a surprise and starts a fresh cooldown on return', () => {
  const egg = new IdleEasterEgg(() => 0);
  egg.step(0, true);
  assert.equal(egg.step(180000, true), true);
  assert.equal(egg.step(180001, false), false);
  assert.deepEqual(egg.snapshot(180001), { active: false, nextInMs: null, remainingMs: 0 });
  egg.step(900000, false);
  assert.equal(egg.step(900001, true), false);
  assert.equal(egg.snapshot(900001).nextInMs, 180000);
});

test('a frozen active clock cannot consume the surprise or its waiting time', () => {
  const egg = new IdleEasterEgg(() => 0);
  egg.step(0, true);
  for (let n = 0; n < 100; n++) egg.step(1000, true);
  assert.equal(egg.snapshot(1000).nextInMs, 179000);
  egg.step(180000, true);
  for (let n = 0; n < 100; n++) assert.equal(egg.step(180000, true), true);
  assert.equal(egg.snapshot(180000).remainingMs, 6000);
});

test('only calm idle can show the surprise, never music, an emotion, or settings', () => {
  assert.equal(idleEasterEggAllowed({ state: 'idle' }, false), true);
  for (const state of [
    'petting',
    'pinching',
    'crying',
    'asking_hug',
    'hugging',
    'study',
    'study_tired',
    'feeding',
  ]) {
    assert.equal(idleEasterEggAllowed({ state }, false), false, state);
  }
  for (const pinchMood of [1, 2, 3])
    assert.equal(idleEasterEggAllowed({ state: 'idle', pinchMood }, false), false);
  assert.equal(idleEasterEggAllowed({ state: 'idle', hugRequired: true }, false), false);
  assert.equal(idleEasterEggAllowed({ state: 'idle' }, true), false);
  assert.equal(idleEasterEggAllowed({ state: 'idle' }, false, true), false);
});

test('probability rolls only once per cooldown and zero cancels an active cameo', () => {
  let draws = 0;
  const egg = new IdleEasterEgg(() => {
    draws++;
    return 0.75;
  });
  egg.step(0, true, 50);
  assert.equal(egg.step(360000, true, 50), false);
  assert.equal(draws, 3); // initial delay, failed roll, next delay
  for (let t = 360001; t < 361000; t++) egg.step(t, true, 50);
  assert.equal(draws, 3);
  assert.equal(egg.step(720000, true, 100), true);
  assert.equal(egg.step(720001, true, 0), false);
  assert.equal(egg.snapshot(720001).nextInMs, null);
  for (let t = 0; t < 1000000; t += 10000) assert.equal(egg.step(t, true, 0), false);
});

test('a successful probability roll displays the cameo and settings reject invalid values', async () => {
  const { DEFAULTS, normalizeSettings } = await import('../src/settings.mjs');
  const egg = new IdleEasterEgg(() => 0.25);
  egg.step(0, true, 50);
  assert.equal(egg.step(240000, true, 50), true);
  assert.equal(DEFAULTS.idleEasterEggEnabled, false);
  assert.equal(DEFAULTS.idleEasterEggChance, 50);
  assert.equal(normalizeSettings({ idleEasterEggChance: 200 }).idleEasterEggChance, 100);
  assert.equal(normalizeSettings({ idleEasterEggChance: -1 }).idleEasterEggChance, 0);
  assert.equal(
    normalizeSettings({ idleEasterEggChance: '25', idleEasterEggEnabled: false })
      .idleEasterEggChance,
    25,
  );
  assert.equal(normalizeSettings({ idleEasterEggChance: NaN }).idleEasterEggChance, 50);
  assert.equal(normalizeSettings({ idleEasterEggEnabled: false }).idleEasterEggEnabled, false);
});

test('new installs and old saved defaults start off, later opt-in survives reload', async () => {
  const { readSettings, saveSettings, hasCurrentEasterEggPreference } = await import(
    '../src/settings.mjs'
  );
  const previous = globalThis.localStorage;
  let stored = null;
  globalThis.localStorage = {
    getItem: () => stored,
    setItem: (_key, value) => {
      stored = value;
    },
  };
  try {
    assert.equal(readSettings().idleEasterEggEnabled, false);
    stored = JSON.stringify({
      idleEasterEggEnabled: true,
      idleEasterEggChance: 35,
      voiceVolume: 22,
      studyMinutes: 40,
    });
    const migrated = readSettings();
    assert.equal(migrated.idleEasterEggEnabled, false);
    assert.equal(migrated.idleEasterEggChance, 35);
    assert.equal(migrated.voiceVolume, 22);
    assert.equal(migrated.studyMinutes, 40);
    assert.equal(hasCurrentEasterEggPreference(), false);
    assert.equal(saveSettings({ ...migrated, idleEasterEggEnabled: true }), true);
    assert.equal(hasCurrentEasterEggPreference(), true);
    assert.equal(readSettings().idleEasterEggEnabled, true);
    stored = 'invalid json';
    assert.equal(hasCurrentEasterEggPreference(), false);
    assert.equal(readSettings().idleEasterEggEnabled, false);
  } finally {
    if (previous === undefined) delete globalThis.localStorage;
    else globalThis.localStorage = previous;
  }
});
