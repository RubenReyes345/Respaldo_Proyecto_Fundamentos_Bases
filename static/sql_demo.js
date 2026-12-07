(function () {
    "use strict";

    const catalogElement = document.getElementById("sql-demo-catalog");
    if (!catalogElement) {
        return;
    }

    let catalog;
    try {
        catalog = JSON.parse(catalogElement.textContent);
    } catch (error) {
        console.error("No se pudo cargar el catálogo SQL demostrativo.", error);
        return;
    }

    function routeLabel(pattern) {
        return pattern
            .replace(/^\^|\$$/g, "")
            .replace(/\\d\+/g, "{id}")
            .replace(/\[\^\/\]\+/g, "{token}")
            .replace(/\(estudiante\|administrador\|superadministrador\)/g, "{tipo_cuenta}");
    }

    function operationFor(method, pathname) {
        return catalog.find(function (item) {
            return item.method === method && new RegExp(item.path).test(pathname);
        });
    }

    function selectedOperation(item, form, submitter) {
        if (!item || !item.variants) {
            return item;
        }

        let value = "";
        if (form && form.getAttribute("action") &&
            new URL(form.getAttribute("action"), window.location.href).pathname === "/interaccion") {
            const action = form.querySelector('[name="accion"]');
            const state = form.querySelector('[name="estado"]');
            value = action && action.value.toLowerCase() === "eliminar"
                ? "eliminar"
                : (state ? state.value : "");
        } else if (submitter && submitter.name) {
            value = submitter.value || "";
        }

        const key = Object.keys(item.variants).find(function (variant) {
            return variant.toLowerCase() === value.toLowerCase();
        });
        return key ? Object.assign({}, item, item.variants[key]) : item;
    }

    function addRow(list, label, value, isCode) {
        const term = document.createElement("dt");
        term.className = "col-sm-3";
        term.textContent = label;
        const description = document.createElement("dd");
        description.className = "col-sm-9";
        if (isCode) {
            const code = document.createElement("code");
            code.textContent = value;
            description.appendChild(code);
        } else {
            description.textContent = value;
        }
        list.append(term, description);
    }

    function makeDisclosure(item, method) {
        const details = document.createElement("details");
        details.className = "sql-demo d-inline-block align-middle";

        const summary = document.createElement("summary");
        summary.className = "btn btn-sm btn-outline-info";
        summary.title = "Ver operación de base de datos";
        summary.setAttribute("aria-label", "Ver operación de base de datos: " + item.title);
        const icon = document.createElement("i");
        icon.className = "bi bi-lightbulb";
        icon.setAttribute("aria-hidden", "true");
        summary.appendChild(icon);
        const hiddenLabel = document.createElement("span");
        hiddenLabel.className = "visually-hidden";
        hiddenLabel.textContent = "Ver operación de base de datos: " + item.title;
        summary.appendChild(hiddenLabel);

        const panel = document.createElement("section");
        panel.className = "sql-demo-panel card shadow-sm p-3";
        panel.setAttribute("aria-label", "Detalle de " + item.title);
        const heading = document.createElement("h3");
        heading.className = "h6 mb-2";
        heading.textContent = item.title;
        panel.appendChild(heading);

        const list = document.createElement("dl");
        list.className = "row small mb-2";
        addRow(list, "Endpoint", method + " " + routeLabel(item.path), true);
        addRow(list, "Tablas", item.tables, false);
        addRow(list, "Operaciones", item.operations, false);
        addRow(list, "Qué hace", item.description, false);
        panel.appendChild(list);

        const note = document.createElement("p");
        note.className = "small text-secondary mb-1";
        note.textContent = "SQL de referencia (fragmento parametrizado); %s representa valores enviados por separado. No se ejecuta desde esta página.";
        panel.appendChild(note);

        const pre = document.createElement("pre");
        pre.className = "sql-demo-query mb-0";
        const code = document.createElement("code");
        code.textContent = item.sql;
        pre.appendChild(code);
        panel.appendChild(pre);
        details.append(summary, panel);
        return details;
    }

    function insertAfter(target, element) {
        if (target.dataset.sqlDemoAdded === "true") {
            return;
        }
        target.dataset.sqlDemoAdded = "true";
        target.insertAdjacentElement("afterend", element);
    }

    const pageOperation = operationFor("GET", window.location.pathname);
    if (pageOperation && document.querySelector("h1") &&
        !document.querySelector(".sql-demo")) {
        insertAfter(document.querySelector("h1"), makeDisclosure(pageOperation, "GET"));
    }

    document.querySelectorAll("form").forEach(function (form) {
        const method = (form.getAttribute("method") || "GET").toUpperCase();
        const action = form.getAttribute("action") || window.location.href;
        const pathname = new URL(action, window.location.href).pathname;
        const item = operationFor(method, pathname);
        if (!item || form.querySelector(".sql-demo")) {
            return;
        }

        const submitters = form.querySelectorAll(
            'button[type="submit"], button:not([type]), input[type="submit"]'
        );
        if (!submitters.length) {
            form.appendChild(makeDisclosure(selectedOperation(item, form, null), method));
            return;
        }
        submitters.forEach(function (submitter) {
            insertAfter(
                submitter,
                makeDisclosure(selectedOperation(item, form, submitter), method)
            );
        });
    });

    document.querySelectorAll("a[href]").forEach(function (link) {
        if (link.nextElementSibling && link.nextElementSibling.matches(".sql-demo")) {
            return;
        }
        const target = new URL(link.href, window.location.href);
        if (target.origin !== window.location.origin) {
            return;
        }
        const item = operationFor("GET", target.pathname);
        if (item) {
            insertAfter(link, makeDisclosure(item, "GET"));
        }
    });

    function openDisclosures() {
        return document.querySelectorAll("details.sql-demo[open]");
    }

    function positionDisclosure(disclosure, panel) {
        const summary = disclosure.querySelector(":scope > summary");
        if (!summary || !panel) {
            return;
        }

        panel.style.visibility = "hidden";
        const triggerRect = summary.getBoundingClientRect();
        const panelRect = panel.getBoundingClientRect();
        const margin = 12;
        const gap = 8;
        const maxLeft = Math.max(margin, window.innerWidth - panelRect.width - margin);
        const left = Math.min(Math.max(margin, triggerRect.left), maxLeft);
        const spaceBelow = window.innerHeight - triggerRect.bottom - margin;
        const spaceAbove = triggerRect.top - margin;
        let top = triggerRect.bottom + gap;

        if (panelRect.height > spaceBelow && spaceAbove > spaceBelow) {
            top = triggerRect.top - panelRect.height - gap;
        }

        const maxTop = Math.max(margin, window.innerHeight - panelRect.height - margin);
        top = Math.min(Math.max(margin, top), maxTop);
        panel.style.left = left + "px";
        panel.style.top = top + "px";
        panel.style.visibility = "";
    }

    const disclosurePanels = new WeakMap();
    let panelId = 0;

    document.querySelectorAll("details.sql-demo").forEach(function (disclosure) {
        const summary = disclosure.querySelector(":scope > summary");
        const panel = disclosure.querySelector(":scope > .sql-demo-panel");
        if (!summary || !panel) {
            return;
        }
        if (!panel.id) {
            panel.id = "sql-demo-panel-" + (++panelId);
        }
        summary.setAttribute("aria-controls", panel.id);
        disclosurePanels.set(disclosure, panel);

        disclosure.addEventListener("toggle", function () {
            if (!disclosure.open) {
                restoreDisclosurePanel(disclosure);
                return;
            }
            openDisclosures().forEach(function (otherDisclosure) {
                if (otherDisclosure !== disclosure) {
                    closeDisclosure(otherDisclosure);
                }
            });
            document.body.appendChild(panel);
            positionDisclosure(disclosure, panel);
        });
    });

    function restoreDisclosurePanel(disclosure) {
        const panel = disclosurePanels.get(disclosure);
        if (panel && panel.parentElement === document.body) {
            disclosure.appendChild(panel);
            panel.style.left = "";
            panel.style.top = "";
            panel.style.visibility = "";
        }
    }

    function closeDisclosure(disclosure) {
        disclosure.open = false;
        restoreDisclosurePanel(disclosure);
    }

    document.addEventListener("click", function (event) {
        let clickedDisclosure = null;
        openDisclosures().forEach(function (disclosure) {
            const panel = disclosurePanels.get(disclosure);
            const summary = disclosure.querySelector(":scope > summary");
            if ((panel && panel.contains(event.target)) ||
                (summary && summary.contains(event.target))) {
                clickedDisclosure = disclosure;
            }
        });

        openDisclosures().forEach(function (disclosure) {
            if (disclosure !== clickedDisclosure) {
                closeDisclosure(disclosure);
            }
        });
    });

    document.addEventListener("keydown", function (event) {
        if (event.key !== "Escape") {
            return;
        }
        const disclosures = openDisclosures();
        disclosures.forEach(function (disclosure) {
            closeDisclosure(disclosure);
            disclosure.querySelector("summary").focus();
        });
    });

    function repositionOpenDisclosures() {
        openDisclosures().forEach(function (disclosure) {
            const panel = disclosurePanels.get(disclosure);
            if (panel && panel.parentElement === document.body) {
                positionDisclosure(disclosure, panel);
            }
        });
    }

    window.addEventListener("resize", repositionOpenDisclosures);
    window.addEventListener("scroll", repositionOpenDisclosures, true);
})();
