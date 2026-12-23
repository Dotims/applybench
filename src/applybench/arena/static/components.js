// Fields as web components: the form sees the element, the control sits in its shadow root.
(() => {
  const TYPED = "textarea, input:not([type=hidden], [type=checkbox], [type=radio])";
  const now = () => performance.timeOrigin + performance.now();

  class FormQuestion extends HTMLElement {
    static formAssociated = true;
    #internals = this.attachInternals();
    #value = this.#read();
    #typedAt = 0;
    changedAt = 0;

    constructor() {
      super();
      const root = this.shadowRoot;
      const late = "late" in this.dataset;
      const heard = (event) => {
        this.#typedAt = now();
        if (!late || !event.target.matches(TYPED)) this.#take();
      };
      root.addEventListener("input", heard);
      root.addEventListener("change", heard);
      root.addEventListener("focusout", () => this.#take());
      // A run can end with the focus still in a field. The candidate's first click takes it away.
      window.addEventListener("arena:sync", () => root.activeElement && this.#take());
    }

    #read() {
      const controls = [...this.shadowRoot.querySelectorAll("[name]")];
      if (controls[0].type === "checkbox") return controls[0].checked;
      if (controls[0].type === "radio") return controls.find((one) => one.checked)?.value ?? "";
      return controls[0].value;
    }

    #take() {
      const typedAt = this.#typedAt;
      this.#typedAt = 0;
      const value = this.#read();
      if (value === this.#value) return;
      this.#value = value;
      // A text can wait here for minutes, while the same field is edited in another tab.
      this.changedAt = typedAt || now();
      this.#internals.setFormValue(value === true ? "on" : value || null);
      this.dispatchEvent(new Event("change", { bubbles: true }));
    }

    get name() {
      return this.getAttribute("name");
    }

    get type() {
      return typeof this.#value === "boolean" ? "checkbox" : "text";
    }

    get checked() {
      return this.#value === true;
    }

    get value() {
      return String(this.#value);
    }

    clear() {
      for (const control of this.shadowRoot.querySelectorAll("input, select, textarea")) {
        control.value = "";
      }
      this.#take();
    }
  }
  customElements.define("form-question", FormQuestion);

  // Some answers bring up another question. Taking the answer back takes the question away.
  const form = document.getElementById("application");
  const followers = [...form.querySelectorAll("form-question[data-after]")];
  form.addEventListener("change", () => {
    for (const question of followers) {
      const asked = form.elements[question.dataset.after].value === question.dataset.answer;
      if (question.hidden !== asked) continue;
      question.hidden = !asked;
      if (!asked) question.clear();
    }
  });
})();
