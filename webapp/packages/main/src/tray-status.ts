import {nativeImage} from 'electron';
import type {NativeImage, Point, Size, Tray} from 'electron';

type TrayState = 0 | 1 | 2 | 3 | 4;
type BadgeState = Exclude<TrayState, 4>;
type Color = readonly [number, number, number];

const MESSAGE_PREFIX = 'ALAS_TRAY_STATUS ';
const DOT_COLORS: Record<Exclude<BadgeState, 0>, Color> = {
  1: [40, 167, 69],
  2: [117, 126, 136],
  3: [220, 53, 69],
};

function paintCircle(bitmap: Buffer, {width, height}: Size, center: Point, radius: number, color: Color) {
  const [red, green, blue] = color;
  const left = Math.max(0, Math.floor(center.x - radius));
  const right = Math.min(width, Math.ceil(center.x + radius + 1));
  const top = Math.max(0, Math.floor(center.y - radius));
  const bottom = Math.min(height, Math.ceil(center.y + radius + 1));
  for (let y = top; y < bottom; y += 1) {
    for (let x = left; x < right; x += 1) {
      const alpha = Math.min(1, Math.max(0, radius + 0.5 - Math.hypot(x - center.x, y - center.y)));
      if (alpha === 0) continue;

      // Electron's Windows bitmap uses premultiplied BGRA channels.
      const offset = (y * width + x) * 4;
      const remaining = 1 - alpha;
      bitmap[offset] = Math.round(blue * alpha + bitmap[offset] * remaining);
      bitmap[offset + 1] = Math.round(green * alpha + bitmap[offset + 1] * remaining);
      bitmap[offset + 2] = Math.round(red * alpha + bitmap[offset + 2] * remaining);
      bitmap[offset + 3] = Math.round(255 * alpha + bitmap[offset + 3] * remaining);
    }
  }
}

function badgeImage(original: NativeImage, color: Color) {
  // Keep the original bitmap size for Electron's Windows HICON conversion.
  const dimensions = original.getSize();
  const {width, height} = dimensions;
  const size = Math.min(width, height);
  const inset = (size - 1) * (1 - 0.705);
  const center = {x: width - 1 - inset, y: height - 1 - inset};
  const radius = size * 0.30;
  const bitmap = original.toBitmap();
  paintCircle(bitmap, dimensions, center, radius, [255, 255, 255]);
  paintCircle(bitmap, dimensions, center, radius - 0.65 * (size / 16), color);
  return nativeImage.createFromBitmap(bitmap, dimensions);
}

export class TrayStatus {
  private tray?: Tray;
  private iconPath?: string;
  private original?: NativeImage;
  private readonly icons = new Map<Exclude<BadgeState, 0>, NativeImage>();
  private state: TrayState = 0;
  private renderedBadge: BadgeState = 0;

  attach(tray: Tray, iconPath: string) {
    this.tray = tray;
    this.iconPath = iconPath;
    this.render();
  }

  receive(line: string) {
    if (!line.startsWith(MESSAGE_PREFIX)) return;
    try {
      const state: unknown = JSON.parse(line.slice(MESSAGE_PREFIX.length));
      if (typeof state !== 'number' || ![0, 1, 2, 3, 4].includes(state)) return;
      this.state = state as TrayState;
      this.render();
    } catch (error) {
      console.warn('Failed to update the Alas tray status:', error);
    }
  }

  reset() {
    this.state = 0;
    this.render();
  }

  private render() {
    if (!this.tray || this.tray.isDestroyed() || !this.iconPath) return;
    const badge = this.state === 4 ? 1 : this.state;
    if (badge !== this.renderedBadge) {
      const original = this.original ??= nativeImage.createFromPath(this.iconPath);
      if (original.isEmpty()) return;
      const image = badge === 0 ? original : this.icons.get(badge) ?? badgeImage(original, DOT_COLORS[badge]);
      if (image.isEmpty()) return;
      if (badge !== 0) this.icons.set(badge, image);
      this.tray.setImage(image);
      this.renderedBadge = badge;
    }
  }
}
