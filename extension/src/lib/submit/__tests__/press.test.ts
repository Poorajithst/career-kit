/**
 * pressSubmit: the one approved Submit press (contract §9 "Auto-submit (kit-1.4)").
 * It re-checks the CAPTCHA and the Submit-control count, then clicks the single
 * control. It never calls form.submit() or form.requestSubmit() itself.
 */
import type { Mock, MockInstance } from 'vitest';
import { pressSubmit } from '../press';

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

let submitted: Mock<(e: Event) => void>;
let clicks: string[];
let submitSpy: MockInstance<HTMLFormElement['submit']>;
let requestSpy: MockInstance<HTMLFormElement['requestSubmit']>;

function mount(controls: string, extra = ''): HTMLFormElement {
  document.body.innerHTML = `<form id="app" action="/apply">
    <label for="first">First Name*</label><input id="first" required value="Jordan">
    <label for="email">Email*</label><input id="email" type="email" required value="jordan@example.com">
    ${extra}${controls}</form>`;
  const form = document.getElementById('app') as HTMLFormElement;
  submitted = vi.fn<(e: Event) => void>((e) => e.preventDefault());
  form.addEventListener('submit', submitted);
  clicks = [];
  for (const el of document.querySelectorAll('[id^="go"]')) {
    el.addEventListener('click', () => clicks.push(el.id));
  }
  submitSpy = vi.spyOn(HTMLFormElement.prototype, 'submit');
  requestSpy = vi.spyOn(HTMLFormElement.prototype, 'requestSubmit');
  return form;
}

afterEach(() => {
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

describe('pressSubmit', () => {
  it('one control: presses it once and the form submits at most once', () => {
    mount('<button type="submit" id="go">Submit application</button>');
    expect(pressSubmit(document)).toEqual({ pressed: true });
    expect(clicks).toEqual(['go']);
    expect(submitted.mock.calls.length).toBeLessThanOrEqual(1);
    expect(submitSpy).not.toHaveBeenCalled();
    // happy-dom emulates the browser's own activation behaviour of a submit button
    // (click → form.requestSubmit(button)); press.ts never calls it (static check in
    // no-submit.test.ts). Any call must be that one, with the button as submitter.
    for (const call of requestSpy.mock.calls) {
      expect(call[0]).toBe(document.getElementById('go'));
    }
    expect(requestSpy.mock.calls.length).toBeLessThanOrEqual(1);
  });

  it('one role=button control: clicks it and never calls submit or requestSubmit', () => {
    mount('<div role="button" id="go">Submit Application</div>');
    expect(pressSubmit(document)).toEqual({ pressed: true });
    expect(clicks).toEqual(['go']);
    expect(submitted).not.toHaveBeenCalled();
    expect(submitSpy).not.toHaveBeenCalled();
    expect(requestSpy).not.toHaveBeenCalled();
  });

  it('two controls: presses nothing', () => {
    mount(
      '<button type="submit" id="go1">Submit</button><input type="submit" id="go2" value="Send">',
    );
    expect(pressSubmit(document)).toEqual({ pressed: false, reason: 'submit-control' });
    expect(clicks).toEqual([]);
    expect(submitted).not.toHaveBeenCalled();
    expect(submitSpy).not.toHaveBeenCalled();
    expect(requestSpy).not.toHaveBeenCalled();
  });

  it('no visible control: presses nothing', () => {
    mount('<button type="submit" id="go" style="display:none">Submit</button>');
    expect(pressSubmit(document)).toEqual({ pressed: false, reason: 'submit-control' });
    expect(clicks).toEqual([]);
  });

  it('a disabled control: presses nothing', () => {
    mount('<button type="submit" id="go" disabled>Submit</button>');
    expect(pressSubmit(document)).toEqual({ pressed: false, reason: 'submit-control' });
    expect(clicks).toEqual([]);
    expect(submitted).not.toHaveBeenCalled();
  });

  it('a visible CAPTCHA: presses nothing', () => {
    mount(
      '<button type="submit" id="go">Submit</button>',
      // srcdoc keeps happy-dom from loading src; the check reads only the src attribute.
      '<iframe srcdoc="" src="https://captcha.example.test/recaptcha/api2/anchor?size=normal"></iframe>',
    );
    expect(pressSubmit(document)).toEqual({ pressed: false, reason: 'captcha' });
    expect(clicks).toEqual([]);
    expect(submitted).not.toHaveBeenCalled();
    expect(submitSpy).not.toHaveBeenCalled();
    expect(requestSpy).not.toHaveBeenCalled();
  });

  it('an invisible reCAPTCHA badge does not stop the press', () => {
    mount(
      '<button type="submit" id="go">Submit</button>',
      '<div class="grecaptcha-badge"><iframe srcdoc="" src="https://captcha.example.test/recaptcha/api2/anchor?size=invisible"></iframe></div>',
    );
    expect(pressSubmit(document)).toEqual({ pressed: true });
    expect(clicks).toEqual(['go']);
  });
});
