import { useEffect, useState } from "react";

type Article = { code: string; title: string };
function Navigation() {
  return <nav className="topbar"><a className="brand" href="/notifications">ADM DTZPP</a><div className="nav-links"><span className="nav-link active">Уведомления</span></div></nav>;
}

const today = new Date().toISOString().slice(0, 10);
function NotificationsPage() {
  const [articles, setArticles] = useState<Article[]>([]); const [article, setArticle] = useState(""); const [status, setStatus] = useState(""); const [busy, setBusy] = useState(false);
  const [identifier, setIdentifier] = useState(""); const [organizationName, setOrganizationName] = useState(""); const [lookupStatus, setLookupStatus] = useState("");
  const [appointmentHour, setAppointmentHour] = useState("08"); const [appointmentMinute, setAppointmentMinute] = useState("00");
  useEffect(() => { void fetch("/notifications/articles").then(async (r) => { if (!r.ok) throw new Error("Не удалось загрузить шаблоны."); return r.json() as Promise<Article[]>; }).then((items) => { setArticles(items); setArticle(items[0]?.code ?? ""); }).catch((error: unknown) => setStatus(error instanceof Error ? error.message : "Ошибка загрузки шаблонов.")); }, []);
  const prescription = article === "letter-prescription";
  const repeatNotice = article === "ruling-190-6-5-3";
  useEffect(() => {
    if (prescription || repeatNotice || !/^\d{12}$/.test(identifier)) { setLookupStatus(""); return; }
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      setLookupStatus("Проверяем подсказку pk.uchet.kz…");
      try {
        const response = await fetch(`/notifications/organization-name?identifier=${encodeURIComponent(identifier)}`, { signal: controller.signal });
        const body = await response.json() as { organization_name?: string; detail?: string };
        if (!response.ok) throw new Error(body.detail ?? "Не удалось найти наименование на pk.uchet.kz.");
        if (body.organization_name) { setOrganizationName(body.organization_name); setLookupStatus("Наименование загружено с pk.uchet.kz. Его можно изменить."); }
      } catch (error) {
        if (!controller.signal.aborted) setLookupStatus(error instanceof Error ? error.message : "Не удалось получить наименование с pk.uchet.kz.");
      }
    }, 400);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [identifier, prescription, repeatNotice]);
  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault(); const form = new FormData(event.currentTarget); const value = (key: string) => String(form.get(key) ?? "");
    const appointmentTime = `${appointmentHour}:${appointmentMinute}`;
    const payload = prescription ? { article, organization_name: value("organization_name"), act_number: value("act_number"), inspection_act_date: value("inspection_act_date"), prescription_number: value("prescription_number"), prescription_date: value("prescription_date"), deadline_date: value("deadline_date"), address: value("address"), appointment_date: value("appointment_date"), appointment_time: appointmentTime, specialist_name: value("specialist_name") }
      : { article, organization_name: value("organization_name"), ...(!repeatNotice ? { identifier: value("identifier") } : {}), appointment_date: value("appointment_date"), appointment_time: appointmentTime, specialist_name: value("specialist_name"), ...(!repeatNotice ? { full_name: value("full_name") } : {}), ...(repeatNotice ? { protocol_number: value("protocol_number") } : {}) };
    setBusy(true); setStatus("Готовим документ…");
    try { const response = await fetch("/notifications", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      if (!response.ok) { const error: { detail?: string } = await response.json(); throw new Error(typeof error.detail === "string" ? error.detail : "Проверьте заполненные поля."); }
      const blob = await response.blob(); const url = URL.createObjectURL(blob); const link = document.createElement("a"); link.href = url; link.style.display = "none"; link.download = response.headers.get("Content-Disposition")?.match(/filename\*=UTF-8''([^;]+)/)?.[1] ? decodeURIComponent(response.headers.get("Content-Disposition")!.match(/filename\*=UTF-8''([^;]+)/)![1]) : "notification.docx"; document.body.appendChild(link); link.click(); link.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000); setStatus("Документ скачан.");
    } catch (error) { setStatus(error instanceof Error ? error.message : "Не удалось создать документ."); } finally { setBusy(false); }
  }
  return <><Navigation/><main className="page narrow"><div className="eyebrow">ADM DTZPP · Документы</div><h1>Уведомления</h1><p className="subtitle">Заполните данные, чтобы сформировать DOCX по утверждённому шаблону.</p><form className="card form-card" onSubmit={(event) => void submit(event)}>
    <label>Шаблон<select value={article} onChange={(event) => setArticle(event.target.value)} required>{articles.map((item) => <option key={item.code} value={item.code}>{item.title}</option>)}</select></label>
    <label>Наименование организации<input name="organization_name" value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} required maxLength={300}/></label>
    {!prescription && lookupStatus && <p className="status" role="status">{lookupStatus}</p>}
    {prescription ? <><label>Номер акта<input name="act_number" required/></label><label>Дата акта проверки<input name="inspection_act_date" type="date" required defaultValue={today}/></label><label>Номер предписания<input name="prescription_number" required/></label><label>Дата предписания<input name="prescription_date" type="date" required defaultValue={today}/></label><label>Срок исполнения<input name="deadline_date" type="date" required defaultValue={today}/></label><label>Адрес<input name="address" defaultValue="г. Астана, ул. Кабанбай батыр, 33, каб. 507" required/></label></>
      : <>{!repeatNotice && <label>ИИН/БИН<input name="identifier" value={identifier} onChange={(event) => setIdentifier(event.target.value.replace(/\D/g, "").slice(0, 12))} inputMode="numeric" pattern="[0-9]{12}" maxLength={12} required/></label>}{!repeatNotice && <label>ФИО заявителя<input name="full_name" required/></label>}{repeatNotice && <label>Номер протокола<input name="protocol_number" required/></label>}</>}
    <label>Специалист<select name="specialist_name" defaultValue="М. Әметова"><option value="М. Әметова">М. Әметова</option><option value="Д.К. Жалелова">Д.К. Жалелова</option></select></label>
    <div className="two-cols"><label>Дата явки<input name="appointment_date" type="date" required defaultValue={today}/></label><label>Время явки (24 часа)<div className="two-cols"><select aria-label="Часы" value={appointmentHour} onChange={(event) => setAppointmentHour(event.target.value)}>{Array.from({ length: 11 }, (_, index) => index + 8).map((hour) => <option key={hour} value={String(hour).padStart(2, "0")}>{String(hour).padStart(2, "0")}</option>)}</select><select aria-label="Минуты" value={appointmentMinute} onChange={(event) => setAppointmentMinute(event.target.value)}><option value="00">00</option><option value="30">30</option></select></div></label></div>
    <button disabled={busy || !article}>{busy ? "Формируем…" : "Скачать DOCX"}</button><p className="status" role="status">{status}</p>
  </form></main></>;
}

export default function App() {
  return <NotificationsPage/>;
}
