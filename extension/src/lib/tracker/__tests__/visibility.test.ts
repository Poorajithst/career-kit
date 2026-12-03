import type { ScanResult, WidgetType } from '@/lib/autofill/types';
import { isFillVisible, isTrulyVisible } from '../visibility';

/** happy-dom has no layout: give every element a 100x20 box unless `data-rect="x,y,w,h"` says otherwise. */
const origRect = Element.prototype.getBoundingClientRect;
beforeAll(() => {
  Element.prototype.getBoundingClientRect = function (this: Element) {
    const [x, y, w, h] = (this.getAttribute('data-rect') ?? '10,10,100,20').split(',').map(Number);
    return {
      x: x!,
      y: y!,
      left: x!,
      top: y!,
      width: w!,
      height: h!,
      right: x! + w!,
      bottom: y! + h!,
      toJSON: () => ({}),
    } as DOMRect;
  };
});
afterAll(() => {
  Element.prototype.getBoundingClientRect = origRect;
});
afterEach(() => {
  document.body.innerHTML = '';
});

function mount(html: string): HTMLElement {
  document.body.innerHTML = html;
  return document.querySelector('[data-target]') as HTMLElement;
}

function field(el: HTMLElement, widgetType: WidgetType, group?: HTMLElement[]): ScanResult {
  return {
    label: 'x',
    category: 'race',
    widgetType,
    ats: 'generic',
    element: el,
    groupElements: group,
  };
}

describe('isTrulyVisible', () => {
  it('a plain visible input is visible', () => {
    expect(isTrulyVisible(mount('<input data-target type="text">'))).toBe(true);
  });

  it.each([
    ['type=hidden', '<input data-target type="hidden">'],
    ['display:none', '<input data-target style="display:none">'],
    ['display:none ancestor', '<div style="display:none"><div><input data-target></div></div>'],
    ['visibility:hidden', '<input data-target style="visibility:hidden">'],
    ['visibility:hidden ancestor', '<div style="visibility:hidden"><input data-target></div>'],
    ['opacity:0', '<input data-target style="opacity:0">'],
    ['opacity:0 ancestor', '<div style="opacity:0"><p><input data-target></p></div>'],
    ['aria-hidden ancestor', '<div aria-hidden="true"><input data-target></div>'],
    ['hidden attribute ancestor', '<div hidden><input data-target></div>'],
    ['inert ancestor', '<div inert><input data-target></div>'],
    ['zero size', '<input data-target data-rect="10,10,0,0">'],
    ['1px visually-hidden', '<input data-target data-rect="10,10,1,1">'],
    ['off-screen left', '<input data-target data-rect="-10000,10,100,20">'],
    ['off-screen top', '<input data-target data-rect="10,-10000,100,20">'],
  ])('%s is not visible', (_name, html) => {
    expect(isTrulyVisible(mount(html))).toBe(false);
  });

  it('below the fold is still visible (inside the document)', () => {
    expect(isTrulyVisible(mount('<input data-target data-rect="10,5000,100,20">'))).toBe(true);
  });
});

describe('isFillVisible (tracker fills only)', () => {
  it('a hidden native select is never visible, even inside a visible container', () => {
    const el = mount(
      '<div><label for="s">Race</label><select data-target id="s" style="display:none"><option>A</option><option>B</option></select></div>',
    );
    expect(isFillVisible(field(el, 'native-select'))).toBe(false);
  });

  it('an opacity:0 select is not visible', () => {
    const el = mount(
      '<select data-target style="opacity:0"><option>A</option><option>B</option></select>',
    );
    expect(isFillVisible(field(el, 'native-select'))).toBe(false);
  });

  it('a styled file input behind a visible label is visible', () => {
    const el = mount(
      '<label for="f">Attach resume</label><input data-target id="f" type="file" style="display:none">',
    );
    expect(isFillVisible(field(el, 'file-upload'))).toBe(true);
  });

  it('a visually-hidden file input in a visible drop zone is visible', () => {
    const el = mount(
      '<div class="dropzone"><input data-target type="file" data-rect="0,0,1,1"></div>',
    );
    expect(isFillVisible(field(el, 'file-upload'))).toBe(true);
  });

  it('a file input in a hidden container is not visible', () => {
    const el = mount(
      '<div style="display:none"><label for="f">Resume</label><input data-target id="f" type="file"></div>',
    );
    expect(isFillVisible(field(el, 'file-upload'))).toBe(false);
  });

  it('a file input under aria-hidden is not visible', () => {
    const el = mount('<div aria-hidden="true"><div><input data-target type="file"></div></div>');
    expect(isFillVisible(field(el, 'file-upload'))).toBe(false);
    const nested = mount(
      '<section><div aria-hidden="true"><input data-target type="file"></div></section>',
    );
    expect(isFillVisible(field(nested, 'file-upload'))).toBe(false);
  });

  it('CSS-hidden radios with visible labels are visible (Lever style)', () => {
    document.body.innerHTML = `
      <label><input type="radio" name="g" style="opacity:0" data-target><span>Yes</span></label>
      <label><input type="radio" name="g" style="opacity:0"><span>No</span></label>`;
    const radios = Array.from(document.querySelectorAll<HTMLElement>('input'));
    expect(isFillVisible(field(radios[0]!, 'radio-group', radios))).toBe(true);
  });

  it('radios whose labels are hidden too are not visible', () => {
    document.body.innerHTML = `
      <div style="position:absolute" data-rect="-9999,0,100,20">
        <label data-rect="-9999,0,100,20"><input type="radio" name="g" style="opacity:0" data-target>Yes</label>
        <label data-rect="-9999,0,100,20"><input type="radio" name="g" style="opacity:0">No</label>
      </div>`;
    const radios = Array.from(document.querySelectorAll<HTMLElement>('input'));
    expect(isFillVisible(field(radios[0]!, 'radio-group', radios))).toBe(false);
  });

  it('a visible text field is visible; a hidden one is not', () => {
    expect(isFillVisible(field(mount('<input data-target>'), 'plain-text'))).toBe(true);
    expect(isFillVisible(field(mount('<input data-target style="opacity:0">'), 'plain-text'))).toBe(
      false,
    );
  });
});
