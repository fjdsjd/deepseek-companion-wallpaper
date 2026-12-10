// Uses the wallpaper's active clock and existing draw loop: no extra timers,
// eager textures, or wall-clock catch-up after a pause.
export function idleEasterEggAllowed(
  { state, pinchMood = 0, hugRequired = false },
  listening,
  blocked = false,
) {
  return state === 'idle' && !pinchMood && !hugRequired && !listening && !blocked;
}

export class IdleEasterEgg {
  constructor(random = Math.random) {
    this.random = random;
    this.reset();
  }
  reset() {
    this.active = false;
    this.nextAt = null;
    this.until = null;
  }
  delay(min, max) {
    return min + Math.max(0, Math.min(1, this.random())) * (max - min);
  }
  step(now, eligible, chance = 100) {
    if (!eligible || !Number.isFinite(chance) || chance <= 0) {
      this.reset();
      return false;
    }
    if (this.active) {
      if (now < this.until) return true;
      this.active = false;
      this.until = null;
      this.nextAt = now + this.delay(180000, 420000);
    } else if (this.nextAt === null) {
      this.nextAt = now + this.delay(180000, 420000);
    } else if (now >= this.nextAt) {
      // One roll per waiting period, never once per animation frame.
      if (chance < 100 && this.random() * 100 >= chance) {
        this.nextAt = now + this.delay(180000, 420000);
        return false;
      }
      this.active = true;
      this.nextAt = null;
      this.until = now + this.delay(6000, 9000);
    }
    return this.active;
  }
  snapshot(now) {
    return {
      active: this.active,
      nextInMs: this.nextAt === null ? null : Math.max(0, this.nextAt - now),
      remainingMs: this.until === null ? 0 : Math.max(0, this.until - now),
    };
  }
}
