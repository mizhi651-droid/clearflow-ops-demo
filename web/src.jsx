const { useEffect, useRef, useState } = React;
const {
  Alert, App: AntApp, Button, ConfigProvider, DatePicker, Drawer, Dropdown, Form, Input, InputNumber,
  Modal, Popconfirm, Select, Space, Spin, Steps, Switch, Table, Tabs, Tag, Tooltip, Upload,
} = antd;

const date = window.dayjs;
const BASE = '/api/v1';
const num = new Intl.NumberFormat('zh-CN');
const one = new Intl.NumberFormat('zh-CN', { maximumFractionDigits: 1 });
const two = new Intl.NumberFormat('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const ROLES = { editor: '起草员', reviewer: '复核员', viewer: '只读观察员' };
const STAGES = { draft: '待复核', reviewed: '已复核', published: '已发布', rejected: '已退回' };
const STAGE_COLORS = { draft: 'gold', reviewed: 'cyan', published: 'green', rejected: 'volcano' };
const VIEWS = { overview: '运营总览', config: '配置管理', versions: '版本与审批', exports: '导出记录' };
const ICONS = {
  logo: 'M3 15c3.1 0 3.8-6 7-6 3.3 0 4.1 6 7.4 6 1.5 0 2.7-1 3.6-2.7M3 10c3.1 0 3.8-6 7-6 3.3 0 4.1 6 7.4 6 1.5 0 2.7-1 3.6-2.7M3 20c3.1 0 3.8-6 7-6 3.3 0 4.1 6 7.4 6 1.5 0 2.7-1 3.6-2.7',
  overview: 'M3.5 4.5h7v6h-7zm10 0h7v9h-7zm-10 9h7v6h-7zm10 3h7v3h-7z',
  config: 'M4 7h4m4 0h8M4 17h8m4 0h4M12 7a2 2 0 1 1-4 0 2 2 0 0 1 4 0Zm4 10a2 2 0 1 1-4 0 2 2 0 0 1 4 0Z',
  layers: 'm12 3 9 5-9 5-9-5 9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5',
  file: 'M6 3.5h8.5L19 8v12.5H6ZM14 4v4.5h4.5M9 13h7m-7 3h7',
  export: 'M12 3v11m-4-4 4 4 4-4M5 15v5h14v-5',
  filter: 'M4 5h16l-6 7v5l-4 2v-7z',
  refresh: 'M20 11a8 8 0 1 0-2.35 6.3M20 5v6h-6',
  chevron: 'm9 6 6 6-6 6',
  down: 'm7 9 5 5 5-5',
  up: 'm7 14 5-5 5 5',
  user: 'M16 7.5a4 4 0 1 1-8 0 4 4 0 0 1 8 0ZM4 21c0-4 3.1-6.5 8-6.5s8 2.5 8 6.5',
  shield: 'M12 3 4.5 6v5.5c0 4.3 2.6 7.5 7.5 9.5 4.9-2 7.5-5.2 7.5-9.5V6L12 3Zm-3 9 2 2 4-4',
  bolt: 'M13 2 5 14h6l-1 8 9-12h-6l1-8Z',
  timer: 'M9 3h6m-3 5v5l3 2M19 6l1.3 1.3M12 21a7.5 7.5 0 1 0 0-15 7.5 7.5 0 0 0 0 15Z',
  target: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18Zm0-4a5 5 0 1 0 0-10 5 5 0 0 0 0 10Zm0-5h.01',
  check: 'm5 12 4 4L19 6',
  swap: 'M4 8h15m-4-4 4 4-4 4M20 16H5m4-4-4 4 4 4',
  award: 'M7 4h10v5a5 5 0 0 1-10 0V4Zm0 2H3v2a4 4 0 0 0 4 4m10-6h4v2a4 4 0 0 1-4 4m-5 2v5m-4 1h8',
  plot: 'M3 4v16h18M6 15l4-5 4 3 6-7',
  empty: 'M5 7h14l2 8v4H3v-4l2-8Zm-2 8h5l1 2h6l1-2h5M8 4h8',
  plus: 'M12 5v14M5 12h14',
  pencil: 'M4 17.5 16 5.5l2.5 2.5-12 12H4v-2.5Zm10-10 2.5 2.5',
  pin: 'M19 10c0 4-7 10-7 10s-7-6-7-10a7 7 0 0 1 14 0Zm-4.5 0a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0Z',
  info: 'M12 11v5m0-8h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0Z',
};

function Icon({ name, size = 17 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={ICONS[name]} /></svg>;
}

const glyph = (name, size = 15) => <span className="inline-icon"><Icon name={name} size={size} /></span>;
const valueText = (value) => Number.isFinite(value) ? num.format(value) : '—';
const rateText = (value) => Number.isFinite(value) ? `${one.format(value)}%` : '—';
const metricRateText = (value) => Number.isFinite(value) ? two.format(value) : '—';
const roleText = (value) => ROLES[value] || value || '—';

function stamp(value) {
  if (!value) return '—';
  const parsed = date(value);
  return parsed.isValid() ? parsed.format('YYYY-MM-DD HH:mm') : String(value);
}

async function api(path, token, options = {}) {
  const { method = 'GET', body, signal, download = false } = options;
  const headers = { ...(token ? { Authorization: `Bearer ${token}` } : {}), ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}) };
  const response = await fetch(`${BASE}${path}`, {
    method, headers, signal, body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const details = await response.json().catch(() => null);
    throw new Error(details?.message || `请求未完成（${response.status}）`);
  }
  if (download) return response.blob();
  return response.status === 204 ? null : response.json();
}

function useResource(path, token) {
  const [tick, setTick] = useState(0);
  const [resource, setResource] = useState({ data: null, loading: true, error: '' });
  useEffect(() => {
    if (!token || !path) return undefined;
    const controller = new AbortController();
    setResource((old) => ({ ...old, loading: true, error: '' }));
    api(path, token, { signal: controller.signal }).then((data) => {
      if (!controller.signal.aborted) setResource({ data, loading: false, error: '' });
    }).catch((error) => {
      if (!controller.signal.aborted) setResource({ data: null, loading: false, error: error.message });
    });
    return () => controller.abort();
  }, [path, token, tick]);
  return { ...resource, refresh: () => setTick((old) => old + 1) };
}

function EmptyState({ children = '暂无数据' }) {
  return <div className="empty"><Icon name="empty" size={24} /><span>{children}</span></div>;
}

function ErrorState({ error, refresh }) {
  return <Alert className="message-row" type="error" showIcon message={error} action={<Button size="small" onClick={refresh}>重试</Button>} />;
}

function Panel({ title, caption, action, children, className = '' }) {
  return <section className={`panel ${className}`}><div className="panel-head"><div><h2>{title}</h2>{caption && <p>{caption}</p>}</div>{action}</div>{children}</section>;
}

function PageHeading({ kicker, title, detail, children }) {
  return <div className="page-heading"><div><div className="page-kicker">{kicker}</div><h1>{title}</h1><p>{detail}</p></div>{children && <div className="heading-actions">{children}</div>}</div>;
}

const metrics = [
  { key: 'leads', name: '获取线索', icon: 'user', detail: '筛选范围内累计', unit: '条' },
  { key: 'ai_rate', name: '智能采集率', icon: 'bolt', detail: 'AI 采集占比', rate: true },
  { key: 'completion_rate', name: '信息完成率', icon: 'check', detail: '采集信息已完备', rate: true },
  { key: 'first_avg_ms', name: '平均首响应', icon: 'timer', unit: 'ms' },
  { key: 'attendance_rate', name: '面试到面率', icon: 'target', detail: '到面数 / 预约数', rate: true },
  { key: 'handoff_rate', name: '转人工率', icon: 'swap', detail: '流转至人工的占比', rate: true },
  { key: 'hires', name: '成功入职', icon: 'award', detail: '已确认入职', unit: '人', accent: true },
];

function Metrics({ values }) {
  return <div className="kpis">{metrics.map((metric) => {
    const current = values[metric.key];
    const detail = metric.key === 'first_avg_ms' ? `P95 ${valueText(values.first_p95_ms)} ms` : metric.detail;
    return <article className={`panel kpi${metric.accent ? ' accent' : ''}`} key={metric.key}>
      <div className="kpi-head"><span className="kpi-icon"><Icon name={metric.icon} size={14} /></span>{metric.name}</div>
      <div className="kpi-value">{metric.rate ? metricRateText(current) : valueText(current)}{Number.isFinite(current) && <span className="kpi-unit">{metric.rate ? '%' : metric.unit}</span>}</div>
      <p className="kpi-sub">{detail}</p>
    </article>;
  })}</div>;
}

function Funnel({ data }) {
  const total = data[0]?.value || 0;
  const max = Math.max(1, ...data.map((step) => step.value));
  const colors = ['#197965', '#25846f', '#419683', '#69ad99', '#8cb8a3', '#c37743'];
  return <Panel title="招募转化漏斗" caption="各环节人数及相对首环节的保留比例" action={<span className="panel-mark"><Icon name="filter" /></span>}>
    <div className="funnel">{data.length ? data.map((step, position) => <div key={step.name} className="funnel-row">
      <span className="funnel-name" title={step.name}>{step.name}</span>
      <span className="funnel-track" aria-hidden="true"><span className="funnel-fill" style={{ display: 'block', width: `${100 * step.value / max}%`, background: position === data.length - 1 ? '#c37743' : colors[position % colors.length] }} /></span>
      <strong className="funnel-value">{valueText(step.value)}</strong><span className="funnel-rate">{total ? rateText(100 * step.value / total) : '—'}</span>
    </div>) : <EmptyState />}</div>
  </Panel>;
}

function chartTime(value) {
  const original = String(value ?? '');
  const match = /^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:?\d{2})?)?$/.exec(original);
  if (!match) return { day: '', date: original.slice(0, 8), clock: original.slice(0, 8), full: original };
  const [, year, month, day, hour, minute, zone] = match;
  const key = `${year}-${month}-${day}`;
  const clock = hour ? `${hour}:${minute}` : '';
  return { day: key, date: `${month}/${day}`, clock: clock || `${month}/${day}`, full: `${key}${clock ? ` ${clock}` : ''}${zone ? ` ${zone}` : ''}` };
}

function timeTicks(times, x, width) {
  const multipleDays = new Set(times.map((time) => time.day).filter(Boolean)).size > 1;
  const last = times.length - 1;
  const separation = Math.max(75, width / 6);
  const ticks = new Map();
  let previous = -1;
  let previousLabel = '';
  times.forEach((time, index) => {
    const label = multipleDays ? time.date : time.clock;
    if (!label || label === previousLabel) return;
    if (index > 0 && (x(index) - x(previous) < separation || index < last && x(last) - x(index) < separation)) return;
    ticks.set(index, label);
    previous = index;
    previousLabel = label;
  });
  return ticks;
}

function Concurrency({ data }) {
  const [hover, setHover] = useState(null);
  const width = 640, height = 215, left = 45, right = 16, top = 14, bottom = 32;
  const w = width - left - right, h = height - top - bottom;
  const max = Math.max(1, ...data.flatMap((item) => [item.active || 0, item.capacity || 0]));
  const step = Math.max(1, Math.ceil(max / 4 / (max >= 40 ? 10 : 1)) * (max >= 40 ? 10 : 1));
  const y = (value) => top + h * (1 - value / (step * 4));
  const x = (index) => left + w * (data.length <= 1 ? 0.5 : index / (data.length - 1));
  const points = (key) => data.map((item, index) => `${x(index)},${y(item[key] || 0)}`).join(' ');
  const active = typeof hover === 'number' ? data[hover] : null;
  const tooltipWidth = 188;
  const tooltipX = active ? Math.min(width - right - tooltipWidth, Math.max(left, x(hover) - tooltipWidth / 2)) : 0;
  const times = data.map((item) => chartTime(item.time));
  const ticks = timeTicks(times, x, w);
  return <Panel title="会话并发趋势" caption="实际并发与设计容量对比" action={<div className="legend"><span><i className="legend-stroke" />实际并发</span><span><i className="legend-stroke capacity" />设计容量</span></div>}>
    <div className="plot">{data.length ? <svg viewBox={`0 0 ${width} ${height}`} aria-label="会话并发与设计容量折线图" role="img" onMouseLeave={() => setHover(null)}>
      {[0, 1, 2, 3, 4].map((tick) => <g key={tick}><path d={`M ${left} ${y(tick * step)} H ${width - right}`} stroke="#e7eeea" strokeWidth="1" /><text x={left - 8} y={y(tick * step) + 3} textAnchor="end">{valueText(tick * step)}</text></g>)}
      <polygon points={`${x(0)},${y(0)} ${points('active')} ${x(data.length - 1)},${y(0)}`} fill="#dceee7" opacity=".82" />
      <polyline points={points('capacity')} fill="none" stroke="#c96a35" strokeWidth="1.5" strokeDasharray="6 4" />
      <polyline points={points('active')} fill="none" stroke="#187a67" strokeWidth="2.4" strokeLinejoin="round" />
      {data.map((item, index) => {
        const start = index === 0 ? left : (x(index - 1) + x(index)) / 2;
        const end = index === data.length - 1 ? width - right : (x(index) + x(index + 1)) / 2;
        const anchor = data.length === 1 ? 'middle' : index === 0 ? 'start' : index === data.length - 1 ? 'end' : 'middle';
        const selectPoint = () => setHover(index);
        return <g key={`${item.time}-${index}`}>
          {ticks.has(index) && <text x={x(index)} y={height - 10} textAnchor={anchor}>{ticks.get(index)}</text>}
          <rect x={start} y={top} width={end - start} height={h} fill="transparent" onMouseEnter={selectPoint} />
          <circle className="plot-marker" tabIndex="0" aria-label={`${times[index].full}，实际 ${item.active}，容量 ${item.capacity}`} onMouseEnter={selectPoint} onFocus={selectPoint} onBlur={() => setHover(null)} cx={x(index)} cy={y(item.active || 0)} r={hover === index ? 4 : 2} fill="#187a67" />
        </g>;
      })}
      {active && <g pointerEvents="none"><path d={`M ${x(hover)} ${top} V ${y(0)}`} stroke="#377d6a" strokeDasharray="3 3"/><rect x={tooltipX} y={top + 4} width={tooltipWidth} height="42" rx="5" fill="#15382e" /><text x={tooltipX + 8} y={top + 20} style={{ fill: '#fff' }}>{times[hover].full}</text><text x={tooltipX + 8} y={top + 35} style={{ fill: '#d6eee3' }}>实际 {valueText(active.active)} · 容量 {valueText(active.capacity)}</text></g>}
    </svg> : <EmptyState>暂无并发数据</EmptyState>}</div>
  </Panel>;
}

const numberColumn = (title, dataIndex, overrides = {}) => ({
  title, dataIndex, key: dataIndex, align: 'right', sorter: (a, b) => (a[dataIndex] || 0) - (b[dataIndex] || 0),
  render: (value) => <span className="number">{valueText(value)}</span>, ...overrides,
});

function SmallTable({ columns, data, rowKey = 'name', emptyText, pageSize = 7, minWidth, ...props }) {
  return <Table size="small" rowKey={rowKey} columns={columns} dataSource={data} pagination={data.length > pageSize ? { pageSize, size: 'small', showSizeChanger: false, hideOnSinglePage: true } : false} scroll={minWidth ? { x: minWidth } : undefined} locale={{ emptyText: <EmptyState>{emptyText || '暂无数据'}</EmptyState>, triggerDesc: '点击降序', triggerAsc: '点击升序', cancelSort: '取消排序' }} {...props} />;
}

function Channels({ data }) {
  const columns = [
    { title: '渠道', dataIndex: 'name', render: (name) => <span className="strong">{name}</span> },
    numberColumn('线索', 'leads'), numberColumn('完成采集', 'completed'), numberColumn('预约', 'booked'),
    numberColumn('到面', 'attended'), numberColumn('入职', 'hires', { render: (value) => <span className="strong number">{valueText(value)}</span> }),
  ];
  return <Panel title="渠道表现" caption="比较各渠道从线索到入职的转化"><div className="table-wrap"><SmallTable columns={columns} data={data} minWidth={395} /></div></Panel>;
}

function Stations({ data }) {
  const columns = [
    { title: '站点', dataIndex: 'name', render: (name, row) => <span className="strong" title={row.city}>{name}</span> },
    { title: '城市', dataIndex: 'city' }, numberColumn('计划', 'quota'), numberColumn('预约', 'booked'),
    numberColumn('缺口', 'gap', { defaultSortOrder: 'descend', render: (value) => <span className={value > 0 ? 'gap-value' : 'number muted'}>{valueText(value)}</span> }),
  ];
  return <Panel title="站点缺口" caption="开放名额与预约量的差额" action={<span className="panel-mark"><Icon name="pin" /></span>}><div className="table-wrap"><SmallTable columns={columns} data={data} rowKey={(row) => `${row.city}-${row.name}`} minWidth={330} pageSize={5} /></div></Panel>;
}

function Quality({ report }) {
  const total = Math.max(1, ...(report.gaps || []).map((row) => row.count));
  const gaps = [...(report.gaps || [])].sort((a, b) => b.count - a.count).slice(0, 5);
  return <Panel title="质检摘要" caption="抽检覆盖与记录缺口 Top 5" className="quality-panel" action={<span className="panel-mark"><Icon name="shield" /></span>}>
    <div className="quality-content">
      <div className="quality-stats"><div className="quality-stat">抽检会话 <b>{valueText(report.sampled)}</b></div><div className="quality-stat">违规记录 <b>{valueText(report.violations)}</b></div></div>
      {gaps.length ? <div className="quality-rows">{gaps.map((item) => <div className="quality-row" key={item.name}><span>{item.name}</span><span className="quality-rail" aria-hidden="true"><i style={{ width: `${100 * item.count / total}%` }} /></span><b className="quality-count">{valueText(item.count)}</b></div>)}</div> : <EmptyState>未记录缺口</EmptyState>}
    </div>
  </Panel>;
}

const filterQuery = (filters) => new URLSearchParams(Object.entries(filters).filter(([, value]) => value)).toString();

function Overview({ token, navigate }) {
  const { message } = AntApp.useApp();
  const [filters, setFilters] = useState({});
  const [exporting, setExporting] = useState(false);
  const query = filterQuery(filters);
  const resource = useResource(`/dashboard${query ? `?${query}` : ''}`, token);
  const data = resource.data;
  const options = data?.options || {};
  const dates = filters.start && filters.end ? [filters.start, filters.end] : options.start && options.end ? [options.start, options.end] : null;
  const headings = dates ? `${dates[0].replaceAll('-', '.')}  —  ${dates[1].replaceAll('-', '.')}` : '招募渠道、站点及服务质量';
  const update = (key, value) => setFilters((previous) => ({ ...previous, [key]: value, ...(key === 'city' ? { station: undefined } : {}) }));

  async function exportData(format) {
    setExporting(true);
    try {
      const blob = await api(`/export?${new URLSearchParams({ format })}${query ? `&${query}` : ''}`, token, { download: true });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `澄流运营数据-${dates?.[0] || '筛选结果'}.${format}`;
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      message.success('已生成导出文件');
    } catch (error) {
      message.error(error.message);
    } finally {
      setExporting(false);
    }
  }

  return <>
    <PageHeading kicker="招募运营" title="运营总览" detail={headings}>
      <Button icon={glyph('refresh')} onClick={resource.refresh} loading={resource.loading && !!data}>刷新</Button>
      <Dropdown trigger={['click']} menu={{ items: [{ key: 'csv', label: '导出 CSV 数据' }, { key: 'xlsx', label: '导出 Excel 工作簿' }, { type: 'divider' }, { key: 'history', label: '查看导出记录' }], onClick: ({ key }) => key === 'history' ? navigate('exports') : exportData(key) }}>
        <Button type="primary" icon={glyph('export')} loading={exporting} disabled={!data || resource.loading}>导出数据 <Icon name="down" size={11} /></Button>
      </Dropdown>
    </PageHeading>
    {resource.error && <ErrorState error={resource.error} refresh={resource.refresh} />}
    <div className="panel filter-bar" aria-label="仪表盘筛选">
      <span className="filter-label"><Icon name="filter" size={15} />筛选</span><span className="filter-divider" />
      {[
        ['channel', '全部渠道', options.channels], ['city', '全部城市', options.cities], ['station', '全部站点', options.stations],
      ].map(([key, label, list]) => <Select key={key} aria-label={label} placeholder={label} allowClear showSearch optionFilterProp="label" value={filters[key]} options={(list || []).map((item) => ({ value: item, label: item }))} onChange={(value) => update(key, value)} />)}
      <DatePicker.RangePicker aria-label="日期范围" format="YYYY-MM-DD" value={dates?.map((item) => date(item)) || null} allowClear={Boolean(filters.start)} placeholder={['开始日期', '结束日期']} disabledDate={(current) => Boolean(current && options.start && options.end && (current.isBefore(date(options.start), 'day') || current.isAfter(date(options.end), 'day')))} onChange={(values) => setFilters((previous) => ({ ...previous, start: values?.[0]?.format('YYYY-MM-DD'), end: values?.[1]?.format('YYYY-MM-DD') }))} />
      <Button type="text" disabled={!query} onClick={() => setFilters({})}>重置</Button><span className="filter-spacer" />
      {Number.isFinite(data?.event_count) && <span className="filter-count">{valueText(data.event_count)} 条运营事件</span>}
    </div>
    {!data && resource.loading && <div className="panel state-wrap"><Spin /></div>}
    {data && <Spin spinning={resource.loading}>
      <Metrics values={data.kpi || {}} />
      <div className="dash-main"><Funnel data={data.funnel || []} /><Concurrency data={data.concurrency || []} /></div>
      <div className="dash-detail"><Channels data={data.channels || []} /><Stations data={data.stations || []} /><Quality report={data.quality || {}} /></div>
    </Spin>}
  </>;
}

const ROLE_OPTIONS = Object.entries(ROLES).map(([value, label]) => ({ value, label }));
const LEVELS = ['L1', 'L2', 'L3'].map((value) => ({ value, label: value }));
const INDEX = { true: '是', false: '否' };
const yesNo = (value) => <Tag color={value ? 'green' : 'default'}>{INDEX[value] || '—'}</Tag>;
const enabledLabel = (value) => <Tag color={value ? 'green' : 'default'}>{value ? '启用' : '停用'}</Tag>;
const topicTitle = (text) => <span className="strong">{text}</span>;

const CONFIG = {
  fields: {
    title: '采集字段', item: '字段', key: (row) => row.key,
    intro: '配置招募数据字段、分级、模型可见范围与保留期限。',
    defaults: { required: false, level: 'L1', model_visible: false, retention_days: 30 },
    fields: [
      ['key', '字段键'], ['label', '字段名称'], ['required', '必填', 'boolean'], ['level', '分级', 'level'],
      ['model_visible', '模型可见', 'boolean'], ['retention_days', '保留（天）', 'integer', 1, 3650],
    ],
    columns: [
      { title: '字段名称', dataIndex: 'label', render: topicTitle }, { title: '字段键', dataIndex: 'key' },
      { title: '必填', dataIndex: 'required', render: yesNo },
      { title: '分级', dataIndex: 'level', render: (value) => <Tag color={{ L1: 'green', L2: 'gold', L3: 'volcano' }[value]}>{value}</Tag> },
      { title: '模型可见', dataIndex: 'model_visible', render: yesNo }, numberColumn('保留（天）', 'retention_days'),
    ],
  },
  nodes: {
    title: '流程节点', item: '节点', key: (row) => row.key,
    intro: '按执行顺序管理招募流程。未成年终止节点始终启用。',
    defaults: { enabled: true },
    fields: [['key', '节点键'], ['label', '节点名称'], ['enabled', '启用', 'boolean']],
    columns: [
      { title: '节点名称', dataIndex: 'label', render: topicTitle }, { title: '节点键', dataIndex: 'key' },
      { title: '状态', dataIndex: 'enabled', render: enabledLabel },
      { title: '限制', render: (_, row) => row.key === 'end_minor' ? <Tag color="gold">取值受保护</Tag> : '—' },
    ],
  },
  policies: {
    title: '知识库', item: '政策', key: (row) => `${row.city}::${row.version}`,
    intro: '按城市和版本维护招募政策。支持导入 UTF-8 文本。',
    defaults: {},
    fields: [['city', '城市'], ['version', '版本号'], ['content', '政策正文', 'file']],
    columns: [
      { title: '城市', dataIndex: 'city', render: topicTitle }, { title: '版本', dataIndex: 'version' },
      { title: '政策内容', dataIndex: 'content', ellipsis: true, render: (value) => <span className="muted">{value}</span> },
    ],
  },
  stations: {
    title: '站点管理', item: '站点', key: (row) => row.id,
    intro: '维护站点归属城市、开放名额和地理坐标。',
    defaults: { open_quota: 0 },
    fields: [
      ['id', '站点 ID'], ['name', '站点名称'], ['city', '城市'], ['open_quota', '开放名额', 'integer', 0],
      ['lat', '纬度', 'decimal', -90, 90], ['lng', '经度', 'decimal', -180, 180],
    ],
    columns: [
      { title: '站点名称', dataIndex: 'name', render: topicTitle }, { title: '城市', dataIndex: 'city' },
      { title: '站点 ID', dataIndex: 'id' }, numberColumn('开放名额', 'open_quota'),
      { title: '纬度', dataIndex: 'lat' }, { title: '经度', dataIndex: 'lng' },
    ],
  },
  accounts: {
    title: '账号管理', item: '账号', key: (row) => row.id,
    intro: '管理演示账号状态与角色。起草和复核默认账号的权限受保护。',
    defaults: { enabled: true, role: 'viewer' },
    fields: [['id', '账号 ID'], ['role', '角色', 'role'], ['enabled', '启用', 'boolean']],
    columns: [
      { title: '账号 ID', dataIndex: 'id', render: topicTitle }, { title: '角色', dataIndex: 'role', render: roleText },
      { title: '状态', dataIndex: 'enabled', render: enabledLabel },
      { title: '限制', render: (_, row) => ['maker', 'checker'].includes(row.id) ? <Tag color="gold">默认账号</Tag> : '—' },
    ],
  },
};

function protectedRow(group, row) {
  return group === 'nodes' && row?.key === 'end_minor' || group === 'accounts' && ['maker', 'checker'].includes(row?.id);
}

function RecordEditor({ group, record, rows, onSave, onClose }) {
  const { message } = AntApp.useApp();
  const [form] = Form.useForm();
  const [fileName, setFileName] = useState('');
  const info = CONFIG[group];
  const locked = protectedRow(group, record);
  const initial = { ...info.defaults, ...record };

  async function importText(file) {
    try {
      const text = new TextDecoder('utf-8', { fatal: true }).decode(await file.arrayBuffer());
      if (!text.trim()) throw new Error('所选文件没有可导入的文本');
      if (text.includes('\u0000')) throw new Error('所选文件含非文本字节');
      form.setFieldValue('content', text);
      setFileName(file.name);
      message.success('已读取政策正文，请核对城市和版本');
    } catch (error) {
      message.error(error instanceof TypeError ? '请选择 UTF-8 编码的文本文件' : error.message);
    }
    return Upload.LIST_IGNORE;
  }

  function submit(values) {
    const next = { ...initial, ...values };
    info.fields.forEach(([name, , type]) => {
      if ((!type || type === 'file') && typeof next[name] === 'string') next[name] = next[name].trim();
    });
    const original = record ? info.key(record) : null;
    if (rows.some((row) => info.key(row) === info.key(next) && info.key(row) !== original)) {
      form.setFields([{ name: info.fields[0][0], errors: ['此标识或城市版本已存在'] }]);
      return;
    }
    onSave(next, original);
  }

  return <Modal open title={`${record ? '编辑' : '新增'}${info.item}`} onCancel={onClose} onOk={() => form.submit()} okText="保存到工作稿" cancelText="取消" width={group === 'policies' ? 670 : 530}>
    <Form form={form} layout="vertical" initialValues={initial} onFinish={submit}>
      {locked && <Alert showIcon type="info" message={group === 'nodes' ? '安全节点不可关闭或更改节点键。' : '该账号的 ID 与角色受保护。'} className="message-row" />}
      <div className="config-editor-grid">
        {info.fields.map(([name, label, type, min, max]) => {
          const disabled = locked && (group === 'nodes' ? ['key', 'enabled'].includes(name) : ['id', 'role'].includes(name));
          const boolean = type === 'boolean';
          const numeric = type === 'integer' || type === 'decimal';
          const rules = boolean ? [] : [{ required: true, message: `请输入${label}`, ...(numeric ? { type: 'number', min, max } : !type || type === 'file' ? { whitespace: true } : {}) }];
          if (type === 'integer') rules.push({ type: 'integer', message: '请输入整数' });
          return <div className={type === 'file' ? 'field-wide' : ''} key={name}>
            {type === 'file' && <div className="editor-top"><Upload accept=".txt,.md,text/plain,text/markdown" showUploadList={false} beforeUpload={importText}><Button icon={glyph('file')}>导入 UTF-8 文本</Button></Upload>{fileName && <span className="file-meta">{fileName}</span>}</div>}
            <Form.Item name={name} label={label} rules={rules} valuePropName={boolean ? 'checked' : 'value'}>
              {boolean ? <Switch disabled={disabled} checkedChildren="是" unCheckedChildren="否" />
                : numeric ? <InputNumber disabled={disabled} min={min} max={max} precision={type === 'integer' ? 0 : undefined} style={{ width: '100%' }} />
                : type === 'level' || type === 'role' ? <Select disabled={disabled} options={type === 'level' ? LEVELS : ROLE_OPTIONS} />
                : type === 'file' ? <Input.TextArea rows={8} placeholder="粘贴政策文本，或使用上方导入。" />
                : <Input disabled={disabled} autoComplete="off" />}
            </Form.Item>
          </div>;
        })}
      </div>
    </Form>
  </Modal>;
}

function RoleMatrix() {
  const columns = [{ title: '权限', dataIndex: 'action' }, ...ROLE_OPTIONS.map(({ label, value }) => ({ title: label, dataIndex: value, render: (allowed) => allowed ? <Tag color="green">允许</Tag> : <span className="muted">—</span> }))];
  const rows = [
    { action: '查看仪表盘与配置', editor: true, reviewer: true, viewer: true },
    { action: '新建草稿与发起回滚', editor: true, reviewer: false, viewer: false },
    { action: '复核或退回草稿', editor: false, reviewer: true, viewer: false },
    { action: '发布通过复核的版本', editor: true, reviewer: true, viewer: false },
  ];
  return <SmallTable columns={columns} data={rows} rowKey="action" minWidth={380} />;
}

function ConfigPage({ token, role, navigate, draftDirty }) {
  const { message } = AntApp.useApp();
  const resource = useResource('/config', token);
  const [tab, setTab] = useState('fields');
  const [work, setWork] = useState(null);
  const [base, setBase] = useState(null);
  const [editor, setEditor] = useState(null);
  const [noteModal, setNoteModal] = useState(false);
  const [note, setNote] = useState('');
  const [saving, setSaving] = useState(false);
  const info = CONFIG[tab];
  const data = resource.data;
  const shown = work || data?.config;
  const pending = (data?.history || []).filter((entry) => entry.status === 'draft' || entry.status === 'reviewed').length;
  const rows = info ? shown?.[tab] || [] : [];
  const changes = !!work && JSON.stringify(work) !== JSON.stringify(data?.config);

  useEffect(() => {
    draftDirty.current = changes;
    if (!changes) return undefined;
    const handler = (event) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', handler);
    return () => {
      draftDirty.current = false;
      window.removeEventListener('beforeunload', handler);
    };
  }, [changes, draftDirty]);

  function startEdit() {
    setWork(data.config);
    setBase(data.version);
  }

  function changeRows(next) {
    setWork((previous) => ({ ...previous, [tab]: next }));
  }

  function reorder(row, amount) {
    const from = rows.findIndex((entry) => info.key(entry) === info.key(row));
    const to = from + amount;
    if (to < 0 || to >= rows.length) return;
    const next = [...rows];
    [next[from], next[to]] = [next[to], next[from]];
    changeRows(next);
  }

  async function saveDraft() {
    if (!changes || !note.trim()) return;
    if (!Number.isInteger(work.capacity) || work.capacity < 1) {
      message.error('请在流程节点中填写有效的设计并发容量');
      return;
    }
    setSaving(true);
    try {
      await api('/config/drafts', token, { method: 'POST', body: { base_version: base, config: work, note: note.trim() } });
      setWork(null);
      setNoteModal(false);
      setNote('');
      resource.refresh();
      message.success('草稿已提交，等待另一身份复核');
    } catch (error) {
      message.error(error.message);
    } finally {
      setSaving(false);
    }
  }

  const cols = info ? [...info.columns] : [];
  if (work && info) cols.push({ title: '顺序', key: 'order', width: 70, render: (_, row) => <Space size={0}>
    <Tooltip title="上移"><Button type="text" size="small" icon={glyph('up', 13)} aria-label="上移" disabled={info.key(row) === info.key(rows[0])} onClick={() => reorder(row, -1)} /></Tooltip>
    <Tooltip title="下移"><Button type="text" size="small" icon={glyph('down', 13)} aria-label="下移" disabled={info.key(row) === info.key(rows[rows.length - 1])} onClick={() => reorder(row, 1)} /></Tooltip>
  </Space> });
  if (work && info || tab === 'policies') cols.push({ title: '操作', key: 'actions', width: work ? 120 : 70, render: (_, row) => work ? <Space size={1}>
    <Button type="link" size="small" onClick={() => setEditor({ record: row })}>编辑</Button>
    <Popconfirm title={`删除这条${info.item}？`} okText="删除" cancelText="取消" onConfirm={() => changeRows(rows.filter((entry) => info.key(entry) !== info.key(row)))}>
      <Button type="link" size="small" danger disabled={protectedRow(tab, row)}>删除</Button>
    </Popconfirm>
  </Space> : <Button type="link" size="small" onClick={() => setEditor({ record: row, read: true })}>查看</Button> });

  return <>
    <PageHeading kicker="运营设置" title="配置管理" detail="维护招募采集、流程、站点及权限，变更须经第二人复核。">
      <Button onClick={() => navigate('versions')} icon={glyph('layers')}>版本与审批</Button>
      {data && role === 'editor' && !work && <Button type="primary" onClick={startEdit} icon={glyph('pencil')}>编辑配置</Button>}
      {work && <><Popconfirm title="放弃本次未提交的修改？" disabled={!changes} okText="放弃" cancelText="继续编辑" onConfirm={() => setWork(null)}><Button onClick={() => { if (!changes) setWork(null); }}>取消编辑</Button></Popconfirm><Button type="primary" disabled={!changes} onClick={() => setNoteModal(true)}>提交复核</Button></>}
    </PageHeading>
    {resource.error && <ErrorState error={resource.error} refresh={resource.refresh} />}
    {!data && resource.loading && <div className="panel state-wrap"><Spin /></div>}
    {data && <section className="panel">
      <div className="config-tabs"><Tabs activeKey={tab} items={[...Object.entries(CONFIG).map(([key, value]) => ({ key, label: value.title })), { key: 'roles', label: '角色权限' }]} onChange={(key) => { setEditor(null); setTab(key); }} /></div>
      <div className="config-body">
        <div className="config-meta"><div className="config-meta-main"><Tag color={work ? 'gold' : 'green'}>{work ? '工作稿' : '当前发布版'}</Tag><span className="version">版本 v{work ? base : data.version}</span>{pending > 0 && <Tag color="gold">{pending} 个待处理版本</Tag>}</div>
          <div className="panel-actions">{tab === 'nodes' && <><span className="muted">设计并发容量</span>{work ? <InputNumber aria-label="设计并发容量" value={work.capacity} min={1} precision={0} onChange={(value) => setWork((previous) => ({ ...previous, capacity: value }))} /> : <span className="strong number">{valueText(shown.capacity)}</span>}</>}
            {work && info && <Button size="small" icon={glyph('plus', 13)} onClick={() => setEditor({ record: null })}>新增{info.item}</Button>}
          </div>
        </div>
        <Alert type="info" showIcon message={info?.intro || '模拟身份遵循固定权限。发布只允许已通过复核的变更。'} className="message-row" />
        {info ? <SmallTable columns={cols} data={rows} rowKey={info.key} minWidth={600} pageSize={9} /> : <RoleMatrix />}
      </div>
    </section>}
    {editor && !editor.read && <RecordEditor group={tab} record={editor.record} rows={rows} onClose={() => setEditor(null)} onSave={(next, original) => {
      changeRows(original === null ? [...rows, next] : rows.map((entry) => info.key(entry) === original ? next : entry));
      setEditor(null);
    }} />}
    {editor?.read && <Drawer open onClose={() => setEditor(null)} title={`${editor.record.city} · ${editor.record.version}`} width={620}><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{editor.record.content}</p></Drawer>}
    <Modal open={noteModal} title="提交草稿复核" onCancel={() => setNoteModal(false)} onOk={saveDraft} confirmLoading={saving} okText="提交草稿" cancelText="返回" okButtonProps={{ disabled: !note.trim() }}>
      <p className="muted" style={{ marginBottom: 10 }}>以 v{base} 为基线。通过第二人复核后才能发布。</p>
      <Input.TextArea rows={4} value={note} onChange={(event) => setNote(event.target.value)} placeholder="填写本次变更说明，便于复核。" maxLength={400} showCount />
    </Modal>
  </>;
}

function detailText(value) {
  if (value === true) return '是';
  if (value === false) return '否';
  return value === undefined || value === null || value === '' ? '—' : String(value);
}

function fieldDiff(oldConfig, newConfig) {
  if (!oldConfig || !newConfig) return [];
  const changes = [];
  for (const [group, info] of Object.entries(CONFIG)) {
    const oldRows = oldConfig[group] || [];
    const newRows = newConfig[group] || [];
    const before = new Map(oldRows.map((row, index) => [info.key(row), { row, index }]));
    const after = new Map(newRows.map((row, index) => [info.key(row), { row, index }]));
    for (const key of new Set([...before.keys(), ...after.keys()])) {
      const old = before.get(key);
      const updated = after.get(key);
      if (old && updated && old.index !== updated.index) changes.push({ key: `${group}-${key}-order`, group: info.title, item: key, field: '顺序', before: old.index + 1, after: updated.index + 1 });
      info.fields.forEach(([field, label]) => {
        if (old?.row[field] !== updated?.row[field]) changes.push({ key: `${group}-${key}-${field}`, group: info.title, item: key, field: label, before: old?.row[field], after: updated?.row[field] });
      });
    }
  }
  if (oldConfig.capacity !== newConfig.capacity) changes.push({ key: 'capacity', group: '流程节点', item: '系统', field: '设计容量', before: oldConfig.capacity, after: newConfig.capacity });
  return changes;
}

function VersionDetail({ selected, data, close, children }) {
  const baseline = selected.base_version === data.version ? data.config : data.history.find((item) => item.id === selected.base_version && item.status === 'published')?.config;
  const diffs = fieldDiff(baseline, selected.config);
  const diffColumns = [
    { title: '配置项', dataIndex: 'group', width: 90 }, { title: '标识', dataIndex: 'item', width: 105 }, { title: '字段', dataIndex: 'field', width: 90 },
    { title: '变更前', dataIndex: 'before', render: (value) => <span className="diff-value diff-old">{detailText(value)}</span> },
    { title: '变更后', dataIndex: 'after', render: (value) => <span className="diff-value diff-new">{detailText(value)}</span> },
  ];
  return <Drawer open onClose={close} width={790} title={`版本 v${selected.id} · ${STAGES[selected.status] || selected.status}`} extra={children}>
    <div className="history-meta"><Tag color={STAGE_COLORS[selected.status]}>{STAGES[selected.status]}</Tag><span className="muted">基线 v{selected.base_version ?? '—'} · {stamp(selected.created_at)}</span></div>
    <Steps className="stage-steps" size="small" current={selected.status === 'published' ? 2 : selected.status === 'reviewed' || selected.status === 'rejected' ? 1 : 0} status={selected.status === 'rejected' ? 'error' : 'process'} items={[{ title: '起草' }, { title: '第二人复核' }, { title: '发布' }]} />
    <p style={{ marginBottom: 8 }}><strong>起草：</strong>{selected.author || '—'}<span className="muted" style={{ margin: '0 8px' }}>·</span><strong>复核：</strong>{selected.reviewer || '—'}</p>
    <p style={{ marginBottom: 16 }}><strong>说明：</strong>{selected.note || '—'}</p>
    {selected.changes?.length > 0 && <Alert className="message-row" type="info" message="变更摘要" description={<ul style={{ margin: '5px 0 0', paddingLeft: 18 }}>{selected.changes.map((line, index) => <li key={index}>{line}</li>)}</ul>} />}
    {!baseline && <Alert className="message-row" type="info" showIcon message="此版本未返回对应的基线快照，可查看版本摘要。" />}
    <SmallTable data={diffs} rowKey="key" columns={diffColumns} emptyText={baseline ? '没有字段差异' : '暂无可对比明细'} minWidth={560} pageSize={10} />
  </Drawer>;
}

function Versions({ token, role, actor, navigate }) {
  const { message } = AntApp.useApp();
  const resource = useResource('/config', token);
  const [status, setStatus] = useState(undefined);
  const [selection, setSelection] = useState(null);
  const [busy, setBusy] = useState(null);
  const data = resource.data;
  const all = data?.history || [];
  const selected = all.find((entry) => entry.id === selection);
  const rows = status ? all.filter((entry) => entry.status === status) : all;

  async function run(entry, action, approve) {
    const label = { review: approve ? '草稿已通过复核' : '草稿已退回', publish: '版本已发布', rollback: '已发起回滚草稿，等待复核' };
    setBusy(entry.id);
    try {
      await api(`/config/${entry.id}/${action}`, token, { method: 'POST', body: action === 'review' ? { approve } : {} });
      message.success(label[action]);
      resource.refresh();
    } catch (error) {
      message.error(error.message);
    } finally {
      setBusy(null);
    }
  }

  function controls(entry) {
    if (entry.status === 'draft' && role === 'reviewer' && entry.author !== actor) return <Space size={4}>
      <Popconfirm title="确认退回这个草稿？" okText="退回" cancelText="取消" onConfirm={() => run(entry, 'review', false)}><Button size="small" danger disabled={busy !== null}>退回</Button></Popconfirm>
      <Popconfirm title="确认通过第二人复核？" okText="通过" cancelText="取消" onConfirm={() => run(entry, 'review', true)}><Button size="small" type="primary" loading={busy === entry.id} disabled={busy !== null && busy !== entry.id}>通过</Button></Popconfirm>
    </Space>;
    if (entry.status === 'reviewed' && role !== 'viewer') return <Popconfirm title="确认发布此版本并应用配置？" okText="发布" cancelText="取消" onConfirm={() => run(entry, 'publish')}><Button size="small" type="primary" loading={busy === entry.id} disabled={busy !== null && busy !== entry.id}>发布</Button></Popconfirm>;
    if (entry.status === 'published' && role === 'editor' && entry.id !== data?.version) return <Popconfirm title="以此旧版创建回滚草稿？" description="回滚同样需要第二人复核。" okText="创建草稿" cancelText="取消" onConfirm={() => run(entry, 'rollback')}><Button size="small" loading={busy === entry.id} disabled={busy !== null && busy !== entry.id}>回滚</Button></Popconfirm>;
    return null;
  }

  const columns = [
    { title: '版本', dataIndex: 'id', width: 115, render: (id) => <Space><strong>v{id}</strong>{id === data?.version && <Tag color="green">当前</Tag>}</Space> },
    { title: '状态', dataIndex: 'status', width: 80, render: (value) => <Tag color={STAGE_COLORS[value]}>{STAGES[value] || value}</Tag> },
    { title: '变更说明', dataIndex: 'note', ellipsis: true, render: (value) => value || '—' },
    { title: '起草', dataIndex: 'author', width: 85, render: (value) => value || '—' },
    { title: '复核', dataIndex: 'reviewer', width: 85, render: (value) => value || '—' },
    { title: '创建时间', dataIndex: 'created_at', width: 138, render: stamp },
    { title: '操作', key: 'actions', width: 176, render: (_, row) => <Space size={4}><Button type="link" size="small" onClick={() => setSelection(row.id)}>查看差异</Button>{controls(row)}</Space> },
  ];

  return <>
    <PageHeading kicker="变更治理" title="版本与审批" detail="查看变更差异，完成双人复核、发布及旧版回滚。"><Button icon={glyph('config')} onClick={() => navigate('config')}>返回配置</Button><Button icon={glyph('refresh')} onClick={resource.refresh} loading={resource.loading}>刷新</Button></PageHeading>
    {resource.error && <ErrorState error={resource.error} refresh={resource.refresh} />}
    <Panel title="配置版本记录" caption={data ? `当前发布版本 v${data.version}` : ''} action={<Select value={status} placeholder="全部状态" aria-label="版本状态" allowClear onChange={setStatus} options={Object.entries(STAGES).map(([value, label]) => ({ value, label }))} style={{ minWidth: 108 }} />}>
      <div className="table-wrap"><SmallTable columns={columns} data={rows} rowKey="id" minWidth={760} loading={resource.loading} emptyText="没有符合筛选条件的版本" /></div>
    </Panel>
    {selected && <VersionDetail selected={selected} data={data} close={() => setSelection(null)}>{controls(selected)}</VersionDetail>}
  </>;
}

function Exports({ token, navigate }) {
  const resource = useResource('/exports', token);
  const columns = [
    { title: '记录 ID', dataIndex: 'id', width: 95 }, { title: '操作账号', dataIndex: 'actor', width: 125 },
    { title: '格式', dataIndex: 'format', width: 90, render: (value) => <Tag color={value === 'xlsx' ? 'green' : 'cyan'}>{value?.toUpperCase() || '—'}</Tag> },
    { title: '数据水印', dataIndex: 'watermark', render: (value) => value ? <span className="number">{value}</span> : '—' },
    { title: '生成时间', dataIndex: 'created_at', width: 170, render: stamp },
  ];
  return <>
    <PageHeading kicker="运营数据" title="导出记录" detail="核对导出操作、格式及数据水印。"><Button onClick={() => navigate('overview')} icon={glyph('overview')}>运营总览</Button><Button icon={glyph('refresh')} onClick={resource.refresh} loading={resource.loading}>刷新</Button></PageHeading>
    {resource.error && <ErrorState error={resource.error} refresh={resource.refresh} />}
    <Panel title="历史导出"><div className="table-wrap"><SmallTable columns={columns} data={resource.data?.items || []} rowKey="id" minWidth={540} loading={resource.loading} emptyText="还没有导出记录" pageSize={10} /></div></Panel>
  </>;
}

const NAV = [
  { label: '运营工作区', links: [['overview', 'overview'], ['config', 'config']] },
  { label: '审核与记录', links: [['versions', 'layers'], ['exports', 'file']] },
];

function viewFromLocation() {
  const fromHash = window.location.hash.slice(1);
  return Object.hasOwn(VIEWS, fromHash) ? fromHash : 'overview';
}

function Workspace() {
  const { message, modal } = AntApp.useApp();
  const [view, setView] = useState(viewFromLocation);
  const [session, setSession] = useState(null);
  const [auth, setAuth] = useState({ loading: true, error: '' });
  const pending = useRef(0);
  const draftDirty = useRef(false);

  async function identify(role) {
    const serial = ++pending.current;
    setAuth({ loading: true, error: '' });
    try {
      const response = await api('/auth/demo', null, { method: 'POST', body: { role } });
      if (serial !== pending.current) return;
      setSession(response);
      setAuth({ loading: false, error: '' });
    } catch (error) {
      if (serial !== pending.current) return;
      setAuth({ loading: false, error: error.message });
      if (session) message.error(error.message);
    }
  }

  useEffect(() => {
    identify('editor');
    const handler = () => setView(viewFromLocation());
    window.addEventListener('hashchange', handler);
    return () => { pending.current += 1; window.removeEventListener('hashchange', handler); };
  }, []);

  function navigate(destination) {
    if (view === destination) return;
    const open = () => {
      window.location.hash = destination;
      setView(destination);
      window.scrollTo(0, 0);
    };
    if (draftDirty.current) {
      modal.confirm({ title: '离开配置管理', content: '当前工作稿尚未提交。', okText: '放弃并离开', cancelText: '继续编辑', onOk: open });
    } else {
      open();
    }
  }

  function switchRole(role) {
    if (role === session?.role) return;
    if (draftDirty.current) {
      modal.confirm({ title: '切换模拟身份', content: '当前工作稿尚未提交。', okText: '放弃并切换', cancelText: '继续编辑', onOk: () => identify(role) });
    } else {
      identify(role);
    }
  }

  return <div className="shell">
    <aside className="rail">
      <div className="brand"><span className="brand-mark"><Icon name="logo" size={24} /></span><div className="brand-text"><div className="brand-name">澄流</div><div className="brand-sub">招募运营台</div></div></div>
      <nav className="rail-nav" aria-label="主导航">{NAV.map((group) => <div className="nav-group" key={group.label}>
        <div className="nav-caption">{group.label}</div>{group.links.map(([key, icon]) => <button type="button" key={key} aria-current={view === key ? 'page' : undefined} title={VIEWS[key]} className={`nav-link${view === key ? ' current' : ''}`} onClick={() => navigate(key)}><Icon name={icon} /><span>{VIEWS[key]}</span></button>)}
      </div>)}</nav>
      <div className="rail-foot"><div className="rail-foot-line"><Icon name="shield" size={15} />演示环境</div><small>合成数据 · 模拟角色</small></div>
    </aside>
    <div className="workspace">
      <header className="top-bar"><div className="top-inner">
        <div className="breadcrumb"><span>澄流运营台</span><span className="crumb-divider"><Icon name="chevron" size={12} /></span><b>{VIEWS[view]}</b></div>
        <div className="top-actions"><Dropdown trigger={['click']} disabled={auth.loading} menu={{ selectable: true, selectedKeys: session ? [session.role] : [], items: ROLE_OPTIONS.map(({ value, label }) => ({ key: value, label })), onClick: ({ key }) => switchRole(key) }}>
          <button type="button" className="top-role" aria-label="切换模拟身份" aria-busy={auth.loading}><span className="role-avatar">{session ? roleText(session.role)[0] : '演'}</span><span><span className="role-name">{session ? roleText(session.role) : '模拟身份'}</span><span className="role-label">{session?.actor || '演示账号'}</span></span><Icon name="down" size={12} /></button>
        </Dropdown></div>
      </div></header>
      <div className="page">
        {!session && auth.loading && <div className="panel state-wrap"><Spin /><span className="muted">正在连接演示环境</span></div>}
        {!session && auth.error && <ErrorState error={auth.error} refresh={() => identify('editor')} />}
        {session && <Spin spinning={auth.loading}><div key={session.role} aria-live="polite">
          {view === 'overview' && <Overview token={session.access_token} navigate={navigate} />}
          {view === 'config' && <ConfigPage token={session.access_token} role={session.role} navigate={navigate} draftDirty={draftDirty} />}
          {view === 'versions' && <Versions token={session.access_token} role={session.role} actor={session.actor} navigate={navigate} />}
          {view === 'exports' && <Exports token={session.access_token} navigate={navigate} />}
        </div></Spin>}
      </div>
    </div>
  </div>;
}

const theme = {
  token: { colorPrimary: '#176e5d', colorInfo: '#176e5d', colorText: '#172927', colorTextSecondary: '#647671', colorBorder: '#d4e1da', borderRadius: 7, fontFamily: '"Segoe UI", "Microsoft YaHei", "PingFang SC", sans-serif', fontSize: 13, controlHeight: 34 },
  components: { Button: { primaryShadow: 'none', defaultShadow: 'none' }, Table: { cellPaddingInlineSM: 9, cellPaddingBlockSM: 8 }, Tabs: { horizontalItemGutter: 23 } },
};

const locale = {
  locale: 'zh-cn',
  Pagination: { prev_page: '上一页', next_page: '下一页', prev_5: '向前 5 页', next_5: '向后 5 页', jump_to: '跳至', page: '页' },
  Modal: { okText: '确认', cancelText: '取消' },
  Popconfirm: { okText: '确认', cancelText: '取消' },
  DatePicker: {
    lang: {
      locale: 'zh_CN', placeholder: '请选择日期', rangePlaceholder: ['开始日期', '结束日期'],
      today: '今天', now: '现在', ok: '确定', clear: '清除', yearFormat: 'YYYY年', monthBeforeYear: false,
      previousMonth: '上个月', nextMonth: '下个月', previousYear: '上一年', nextYear: '下一年',
      previousDecade: '上一年代', nextDecade: '下一年代', previousCentury: '上一世纪', nextCentury: '下一世纪',
      shortWeekDays: ['日', '一', '二', '三', '四', '五', '六'],
      shortMonths: ['一月', '二月', '三月', '四月', '五月', '六月', '七月', '八月', '九月', '十月', '十一月', '十二月'],
    },
    timePickerLocale: { placeholder: '请选择时间' },
  },
};

ReactDOM.createRoot(document.getElementById('root')).render(
  <ConfigProvider theme={theme} locale={locale}><AntApp><Workspace /></AntApp></ConfigProvider>
);
