/**
 * Page check before an approved auto-submit (contract §9 "Auto-submit (kit-1.4)"):
 * CAPTCHA, required fields, attestations and the count of Submit controls.
 */
import { checkPage, findSubmitControls } from '../page-check';

/** happy-dom has no layout: every element gets a 100x20 box unless `data-rect="x,y,w,h"` says otherwise. */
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

/** `srcdoc` keeps happy-dom from loading `src`; the page check reads only the `src` attribute. */
function frame(src: string, extra = ''): string {
  return `<iframe srcdoc="" src="${src}" ${extra}></iframe>`;
}

const ANCHOR = 'https://captcha.example.test/recaptcha/api2/anchor?k=site-key&amp;size=normal';
const INVISIBLE =
  'https://captcha.example.test/recaptcha/api2/anchor?k=site-key&amp;size=invisible';

/** A clean Greenhouse-shaped form, every required field filled by the packet. */
function greenhouseForm(extra = ''): string {
  return `
    <a href="#application">Apply for this job</a>
    <button type="button" id="top-apply">Apply</button>
    <div id="application">
      <form id="application-form" action="/apply">
        <div class="field"><label for="first_name">First Name<span class="asterisk">*</span></label>
          <input id="first_name" type="text" aria-required="true" value="Jordan"></div>
        <div class="field"><label for="last_name">Last Name<span class="asterisk">*</span></label>
          <input id="last_name" type="text" aria-required="true" value="Example"></div>
        <div class="field"><label for="email">Email<span class="asterisk">*</span></label>
          <input id="email" type="email" required value="jordan@example.com"></div>
        <div class="field"><label for="phone">Phone</label><input id="phone" type="tel"></div>
        <div class="field"><label for="country">Country*</label>
          <select id="country" required><option value="">Select...</option>
            <option value="US" selected>United States</option></select></div>
        <div class="field"><label for="resume">Resume/CV*</label>
          <input id="resume" type="file" style="display:none"><button type="button">Attach</button></div>
        <fieldset><legend>Are you legally authorized to work in the United States?*</legend>
          <label><input type="radio" name="auth" value="Yes" checked>Yes</label>
          <label><input type="radio" name="auth" value="No">No</label></fieldset>
        <label><input type="checkbox" id="updates">Send me job updates</label>
        ${extra}
        <button type="submit" id="go">Submit application</button>
      </form>
    </div>`;
}

function mountGreenhouse(extra = ''): void {
  document.body.innerHTML = greenhouseForm(extra);
  const resume = document.getElementById('resume') as HTMLInputElement;
  Object.defineProperty(resume, 'files', { value: { length: 1 }, configurable: true });
}

describe('checkPage: a clean Greenhouse form', () => {
  it('no CAPTCHA, no attestation, one Submit control, every required field filled', () => {
    mountGreenhouse();
    const check = checkPage(document);
    expect(check).toMatchObject({ captcha: false, attestations: [], submitControls: 1 });
    expect(check.required).toEqual([
      { label: 'first name', empty: false },
      { label: 'last name', empty: false },
      { label: 'email', empty: false },
      { label: 'country', empty: false },
      { label: 'resumecv', empty: false },
      { label: 'are you legally authorized to work in the united states', empty: false },
    ]);
  });

  it('an unchosen file and an unanswered radio group are empty', () => {
    mountGreenhouse();
    Object.defineProperty(document.getElementById('resume'), 'files', { value: { length: 0 } });
    (document.querySelector('input[value="Yes"]') as HTMLInputElement).checked = false;
    const empty = checkPage(document).required.filter((r) => r.empty);
    expect(empty.map((r) => r.label)).toEqual([
      'resumecv',
      'are you legally authorized to work in the united states',
    ]);
  });
});

describe('checkPage: CAPTCHA', () => {
  it('a visible reCAPTCHA anchor iframe is a CAPTCHA', () => {
    mountGreenhouse(`<div class="captcha">${frame(ANCHOR, 'title="reCAPTCHA"')}</div>`);
    expect(checkPage(document).captcha).toBe(true);
  });

  it.each([
    ['hCaptcha', 'https://captcha.example.test/hcaptcha/checkbox.html'],
    ['Turnstile', 'https://example.com/cdn-cgi/challenge-platform/turnstile/if/ov2'],
    ['Arkose', 'https://client-api.example.com/arkoselabs/fc/gc/'],
  ])('a visible %s iframe is a CAPTCHA', (_name, src) => {
    mountGreenhouse(frame(src));
    expect(checkPage(document).captcha).toBe(true);
  });

  it('the same iframe with size=invisible is not', () => {
    mountGreenhouse(frame(INVISIBLE));
    expect(checkPage(document).captcha).toBe(false);
  });

  it('the same iframe inside .grecaptcha-badge is not', () => {
    mountGreenhouse(
      `<div class="grecaptcha-badge" data-style="bottomright">${frame(ANCHOR)}</div>`,
    );
    expect(checkPage(document).captcha).toBe(false);
  });

  it('a zero-size or hidden CAPTCHA iframe is not', () => {
    mountGreenhouse(
      `${frame(ANCHOR, 'data-rect="0,0,0,0"')}<div style="display:none">${frame(ANCHOR)}</div>`,
    );
    expect(checkPage(document).captcha).toBe(false);
  });

  it('a non-CAPTCHA iframe is not', () => {
    mountGreenhouse(frame('https://example.com/embedded-video'));
    expect(checkPage(document).captcha).toBe(false);
  });

  it.each([
    ['.h-captcha', '<div class="h-captcha" data-sitekey="k"></div>'],
    ['.cf-turnstile', '<div class="cf-turnstile" data-sitekey="k"></div>'],
    ['.g-recaptcha', '<div class="g-recaptcha" data-sitekey="k"></div>'],
  ])('a visible %s widget is a CAPTCHA', (_name, html) => {
    mountGreenhouse(html);
    expect(checkPage(document).captcha).toBe(true);
  });

  it('an invisible .g-recaptcha widget or one inside .grecaptcha-badge is not', () => {
    mountGreenhouse(
      '<div class="g-recaptcha" data-size="invisible"></div>' +
        '<div class="grecaptcha-badge"><div class="g-recaptcha"></div></div>',
    );
    expect(checkPage(document).captcha).toBe(false);
  });

  it('a hidden widget is not', () => {
    mountGreenhouse('<div class="h-captcha" style="display:none"></div>');
    expect(checkPage(document).captcha).toBe(false);
  });
});

describe('checkPage: required fields', () => {
  it('an empty aria-required select is listed as empty', () => {
    mountGreenhouse(`<label for="src">How did you hear about us?</label>
      <select id="src" aria-required="true"><option value="">Select...</option>
        <option value="web">Website</option></select>`);
    expect(checkPage(document).required).toContainEqual({
      label: 'how did you hear about us',
      empty: true,
    });
  });

  it('an empty input whose label ends with * is listed as empty', () => {
    mountGreenhouse('<label for="city">Current city *</label><input id="city" type="text">');
    expect(checkPage(document).required).toContainEqual({ label: 'current city', empty: true });
  });

  it('an empty required textarea and an unchecked required checkbox are empty', () => {
    mountGreenhouse(`<label for="why">Why us?</label><textarea id="why" required></textarea>
      <label><input type="checkbox" id="terms" required>Accept the privacy notice</label>`);
    const req = checkPage(document).required;
    expect(req).toContainEqual({ label: 'why us', empty: true });
    expect(req).toContainEqual({ label: 'accept the privacy notice', empty: true });
  });

  it('each required checkbox in a fieldset stands alone; a plain checkbox group is one field', () => {
    mountGreenhouse(`<fieldset><legend>Consents</legend>
        <label><input type="checkbox" required checked>Accept the privacy notice</label>
        <label><input type="checkbox" required>Accept the data retention notice</label></fieldset>
      <fieldset><legend>Preferred locations*</legend>
        <label><input type="checkbox" value="ny">New York</label>
        <label><input type="checkbox" value="sf" checked>San Francisco</label></fieldset>`);
    const req = checkPage(document).required;
    // Mira's resolveLabel names a lone checkbox in a fieldset by the legend (as the fill report does).
    expect(req.filter((r) => r.label === 'consents')).toEqual([
      { label: 'consents', empty: false },
      { label: 'consents', empty: true },
    ]);
    expect(req).toContainEqual({ label: 'preferred locations', empty: false });
  });

  it('a whitespace-only value is empty', () => {
    mountGreenhouse('<label for="city">City*</label><input id="city" type="text" value="   ">');
    expect(checkPage(document).required).toContainEqual({ label: 'city', empty: true });
  });

  it('a styled combobox showing a chosen value is not empty', () => {
    mountGreenhouse(`<div class="select"><label for="school">School*</label>
      <div class="select__control"><div class="select__single-value">Example State University</div>
      <input id="school" role="combobox" aria-required="true"></div></div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'school', empty: false });
  });

  it('a styled combobox with nothing chosen is empty', () => {
    mountGreenhouse(`<div class="select"><label for="school">School*</label>
      <div class="select__control"><input id="school" role="combobox" aria-required="true"></div></div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'school', empty: true });
  });

  it('a hidden required field is not listed', () => {
    mountGreenhouse(`<div style="display:none"><label for="x">Hidden*</label>
      <input id="x" type="text" required></div>`);
    expect(checkPage(document).required.map((r) => r.label)).not.toContain('hidden');
  });

  it('a field that is not required is not listed', () => {
    mountGreenhouse();
    expect(checkPage(document).required.map((r) => r.label)).not.toContain('phone');
  });
});

describe('checkPage: the required marker on every label source (I1, R6)', () => {
  it('a * on the label[for] counts when aria-label names the field', () => {
    mountGreenhouse('<label for="x">Current city*</label><input id="x" aria-label="Current city">');
    expect(checkPage(document).required).toContainEqual({ label: 'current city', empty: true });
  });

  it("Lever's ✱ on .application-label counts", () => {
    mountGreenhouse(`<div class="application-question">
      <div class="application-label">Current company<span class="required">✱</span></div>
      <div class="application-field"><input type="text" name="org" aria-label="Current company"></div>
    </div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'current company', empty: true });
  });

  it('a ✱ on a wrapping label counts', () => {
    mountGreenhouse(`<label>Full name<span class="required">✱</span>
      <input type="text" name="name" aria-label="Full name" value="Jordan Example"></label>`);
    expect(checkPage(document).required).toContainEqual({ label: 'full name', empty: false });
  });

  it('a * on an aria-labelledby target counts', () => {
    mountGreenhouse(`<span id="pr-label">Pronouns *</span>
      <input type="text" aria-labelledby="pr-label" aria-label="Pronouns">`);
    expect(checkPage(document).required).toContainEqual({ label: 'pronouns', empty: true });
  });

  it('a * on the fieldset legend counts', () => {
    mountGreenhouse(`<fieldset><legend>Mailing address*</legend>
      <input type="text" aria-label="Street"></fieldset>`);
    expect(checkPage(document).required).toContainEqual({ label: 'street', empty: true });
  });
});

describe('checkPage: fields outside the chosen form (I2, R7)', () => {
  const APPLICATION = `<div id="application">
      <label for="fn">First Name*</label><input id="fn" value="Jordan">
      <label for="ln">Last Name*</label><input id="ln" value="Example">
      <label for="city">City*</label><input id="city">
      <div role="button" id="go">Submit application</div>
    </div>
    <form id="news"><label for="nl">Newsletter email</label><input id="nl"><button id="nl-go">Sign up</button></form>`;

  it('a div application plus a one-field newsletter form: body is the root, both buttons count', () => {
    document.body.innerHTML = APPLICATION;
    const check = checkPage(document);
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['go', 'nl-go']);
    expect(check.submitControls).toBe(2);
    expect(check.required).toContainEqual({ label: 'city', empty: true });
  });

  it('more visible fields outside any form than in the best form: body is the root', () => {
    document.body.innerHTML = `${APPLICATION}
      <form id="search"><label for="q">Search</label><input id="q"><label for="loc">Where</label>
        <input id="loc"><button type="submit" id="s-go">Search</button></form>`;
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['go', 'nl-go', 's-go']);
  });

  it('a required empty field outside the chosen form is listed', () => {
    mountGreenhouse();
    const outside = document.createElement('div');
    outside.innerHTML = '<label for="ref">Referral code*</label><input id="ref">';
    document.body.appendChild(outside);
    const check = checkPage(document);
    expect(check.submitControls).toBe(1);
    expect(check.required).toContainEqual({ label: 'referral code', empty: true });
  });

  it('an attestation outside the chosen form is listed', () => {
    mountGreenhouse();
    const outside = document.createElement('div');
    outside.innerHTML = '<label><input type="checkbox">I certify the above is accurate</label>';
    document.body.appendChild(outside);
    expect(checkPage(document).attestations).toEqual(['i certify the above is accurate']);
  });
});

describe('checkPage: required fields behind a styled proxy (I3, R8)', () => {
  it('a display:none select2-style <select required> with a visible sibling widget is listed', () => {
    mountGreenhouse(`<div class="field"><label for="deg">Degree</label>
      <select id="deg" required style="display:none"><option value=""></option>
        <option value="ms">Master's</option></select>
      <span class="select2-container"><span class="select2-selection">Select...</span></span></div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'degree', empty: true });
  });

  it('an opacity:0 required input inside a visible wrapper is listed', () => {
    mountGreenhouse(`<div class="custom-widget"><label for="start">Start date</label>
      <input id="start" required style="opacity:0"></div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'start date', empty: true });
  });

  it('a 1px-clipped required select is listed', () => {
    mountGreenhouse(`<div class="field"><label for="st">State</label>
      <select id="st" required data-rect="0,0,1,1"><option value=""></option></select></div>`);
    expect(checkPage(document).required).toContainEqual({ label: 'state', empty: true });
  });

  it('a required input inside a display:none section is not listed', () => {
    mountGreenhouse(`<section style="display:none"><label for="vis">Visa number</label>
      <input id="vis" required></section>`);
    expect(checkPage(document).required.map((r) => r.label)).not.toContain('visa number');
  });

  it('a required input inside a [hidden] or visibility:hidden section is not listed', () => {
    mountGreenhouse(`<div hidden><label for="h1">Alpha</label><input id="h1" required></div>
      <div style="visibility:hidden"><label for="h2">Beta</label><input id="h2" required></div>`);
    const labels = checkPage(document).required.map((r) => r.label);
    expect(labels).not.toContain('alpha');
    expect(labels).not.toContain('beta');
  });
});

describe('checkPage: attestations', () => {
  const CERTIFY =
    'I certify that the information provided in this application is true and complete.';

  it('a certification checkbox is listed even when checked', () => {
    mountGreenhouse(`<label><input type="checkbox" id="cert" checked>${CERTIFY}</label>`);
    expect(checkPage(document).attestations).toEqual([
      'i certify that the information provided in this application is true and complete',
    ]);
  });

  it('a radio-group attestation is listed', () => {
    mountGreenhouse(`<fieldset><legend>I acknowledge the employment terms*</legend>
      <label><input type="radio" name="ack" value="Yes" checked>Yes</label>
      <label><input type="radio" name="ack" value="No">No</label></fieldset>`);
    expect(checkPage(document).attestations).toEqual(['i acknowledge the employment terms']);
  });

  it('a text signature is listed only when empty', () => {
    mountGreenhouse(
      '<label for="sig">Electronic Signature</label><input id="sig" type="text" value="Jordan Example">',
    );
    expect(checkPage(document).attestations).toEqual([]);
    (document.getElementById('sig') as HTMLInputElement).value = '';
    expect(checkPage(document).attestations).toEqual(['electronic signature']);
  });

  it.each([
    'Under penalty of perjury, the above is accurate',
    'The answers are true, and correct',
    'E-signature',
    'I agree to the terms',
  ])('"%s" is an attestation', (text) => {
    mountGreenhouse(`<label><input type="checkbox">${text}</label>`);
    expect(checkPage(document).attestations).toHaveLength(1);
  });

  it('ordinary questions are not attestations', () => {
    mountGreenhouse(`<label><input type="checkbox">I am open to relocation</label>
      <label for="cover">Cover letter</label><textarea id="cover"></textarea>`);
    expect(checkPage(document).attestations).toEqual([]);
  });
});

describe('findSubmitControls', () => {
  it('two submit buttons count as two', () => {
    mountGreenhouse('<input type="submit" value="Send">');
    expect(checkPage(document).submitControls).toBe(2);
  });

  it('a hidden submit button is not counted', () => {
    mountGreenhouse(
      '<button type="submit" style="display:none">Submit</button>' +
        '<button type="submit" hidden>Submit</button>' +
        '<input type="submit" value="Send" data-rect="0,0,0,0">',
    );
    expect(checkPage(document).submitControls).toBe(1);
  });

  it('a button without type inside the form is a Submit control', () => {
    document.body.innerHTML = `<form><label for="a">Name</label><input id="a">
      <button id="b">Next</button></form>`;
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['b']);
  });

  it('a type=button control and a button outside the chosen form are not', () => {
    document.body.innerHTML = `<form id="search"><input name="q"></form>
      <form id="app"><label for="a">Name</label><input id="a"><label for="b">Email</label><input id="b">
        <button type="button">Add another</button><button type="submit" id="go">Send</button></form>`;
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['go']);
  });

  it('the form with the most visible fields is the root', () => {
    document.body.innerHTML = `
      <form id="news"><label for="n">Email</label><input id="n"><button id="n-go">Sign up</button></form>
      <form id="app"><label for="a">Name</label><input id="a"><label for="b">Email</label><input id="b">
        <label for="c">Phone</label><input id="c"><button type="submit" id="go">Submit</button></form>`;
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['go']);
  });

  it('with no form, buttons named like Submit in the body count, deduplicated', () => {
    document.body.innerHTML = `<div class="fieldEntry"><label for="a">Name</label><input id="a"></div>
      <div role="button" id="r">Submit Application</div>
      <button id="b" role="button">Apply now</button>
      <button id="c">Save draft</button>
      <span role="button" id="d">Cancel</span>`;
    expect(findSubmitControls(document).map((el) => el.id)).toEqual(['r', 'b']);
  });

  it.each([
    'Submit',
    'submit application',
    'Submit your application',
    'Apply',
    'Apply now!',
    'Send application',
  ])('a button named "%s" counts', (text) => {
    document.body.innerHTML = `<div><button type="button">${text}</button></div>`;
    expect(findSubmitControls(document)).toHaveLength(1);
  });
});
