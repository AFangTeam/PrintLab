import {t as tr, nozzleRoute, getLanguage} from './i18n.js';
import React from 'react';
import {RefreshCw,Package,Info,Clock3} from 'lucide-react';
import {materialDisplayColor,materialEnglishLabel,deviceRemainingLabel,inventoryRemainingLabel} from './presentation';
import './materials.css';

const states={get loaded() { return tr("已装料"); },get empty() { return tr("空槽"); },get identifying() { return tr("识别中"); },get unidentified() { return tr("已装 · 信息未识别"); },get unknown() { return tr("状态未知"); }};
const stamp=value=>{if(value==null)return tr("未知");const n=typeof value==='number'?value*1000:value;const d=new Date(n);return Number.isNaN(+d)?tr("未知"):d.toLocaleString(getLanguage(),{month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'})};

function SlotColor({slot}) {
 const {hex}=materialDisplayColor(slot);
 if(!hex)return null;
 return <span className="material-color-dot" style={{background:hex}}/>;
}

export function AMSSlots({device,onRefresh}) {
 const data=device?.material_slots,modules=data?.modules||[];
 return <section className="material-slots-section" aria-label={tr("AMS 实时装料")}><div className="section-heading"><div><span className="eyebrow">LOADED MATERIALS</span><h2>{tr("当前装料")}</h2></div>{onRefresh&&<button className="button secondary" onClick={onRefresh}><RefreshCw size={16}/>{tr("刷新装料")}</button>}</div>
 <div className="material-read-time"><Clock3 size={16}/><span>{tr("读取")} {stamp(data?.observed_at||device?.updated_at)} {tr("· 设备数据")} {stamp(data?.source_timestamp)}{!data?.fresh?(" " + tr("· 已过期或时间未知")):''}</span></div>
 {modules.length?modules.map(module=><div className="material-ams-module" key={module.name}><h3>{tr(module.name)}</h3><div className="material-slot-grid">{module.slots.map(slot=><article className={`material-slot-card slot-${slot.state}`} key={slot.slot_number}><header><strong>{tr("槽位")} {slot.slot_number}</strong><span className="status">{states[slot.state]||states.unknown}</span></header><div className="material-slot-identity"><SlotColor slot={slot}/><h4>{slot.english_label||'Material not identified'}</h4></div><p className="material-part-number">{slot.material_number?tr("料号 {0}", slot.material_number):tr("料号待核实")}{slot.spool_id!=null?tr("· 料卷 {0}", slot.spool_id):''}</p><p className="material-slot-route">{nozzleRoute(slot.route)}</p><p className="material-report">{deviceRemainingLabel(slot)}</p><details className="material-diagnostic"><summary>{tr("槽位诊断")}</summary><dl><div><dt>{tr("设备 AMS / tray")}</dt><dd>{slot.diagnostics?.ams_id??'—'} / {slot.diagnostics?.tray_id??'—'}</dd></div><div><dt>{tr("物理挤出机编号")}</dt><dd>{slot.diagnostics?.physical_extruder_id??tr("未知")}</dd></div><div><dt>{tr("设备状态码")}</dt><dd>{slot.diagnostics?.reported_state??tr("未知")}</dd></div><div><dt>{tr("台账关联核对")}</dt><dd>{slot.assignment_matches?tr("系列/色值一致"):tr("未知或有差异")}</dd></div></dl></details></article>)}</div></div>):<div className="material-data-empty"><Package size={26}/><p>{tr("尚未读到可用槽位数据；不按历史装料猜测当前状态。")}</p></div>}
 <p className="material-support-note"><Info size={16}/><span>{data?.note||tr("按实际料位和喷嘴路线找料。")}{tr("设备报告100%也不表示打印后仍为满卷。")}</span></p></section>;
}

export function MaterialInventory({inventory}) {
 const items=inventory?.items||[],uncertain=items.some(m=>m.possible_duplicate_ids?.length);
 return <div className="material-inventory-section"><div className="material-read-time"><Clock3 size={16}/><span>{tr("台账读取")} {stamp(inventory?.updated_at)} {tr("· 料卷记录与当前装料分开展示")}</span></div>
 {uncertain&&<p className="material-identity-warning"><Info size={18}/><span>{tr("RFID和手工记录可能对应同一卷，尚未核实。保留独立记录，不合并或合计可用克数。")}</span></p>}
 {items.length?<div className="material-ledger-grid">{items.map((m,i)=>{const color=materialDisplayColor(m);return <article className="material-ledger-card" key={m.id??i}><div className="material-ledger-heading">{color.hex?<div className="spool-swatch" style={{'--spool':color.hex}}><span/></div>:<div className="spool-unknown" aria-hidden="true">?</div>}<div><h3>{materialEnglishLabel(m)}</h3><p>{m.material_number?tr("料号 {0}", m.material_number):tr("料号待核实")}{m.id!=null?tr("· 料卷 {0}", m.id):''}</p>{!color.hex&&<p className="material-muted">{tr("色值未知")}</p>}</div></div><p className="material-actual-unknown">{tr("实际余量未知")}</p><progress max="100" aria-label={tr("账面估算余量")} value={m.estimated_remaining_percent??m.remaining_percent??undefined}/><p className="material-ledger-estimate">{inventoryRemainingLabel(m)}</p>{m.identity_note&&<p className="material-identity-note">{m.identity_note}</p>}<details className="material-ledger-evidence"><summary>{tr("查看余量依据")}</summary><dl><div><dt>{tr("台账来源")}</dt><dd>{m.data_origin==='rfid_auto'?tr("RFID自动记录"):m.data_origin==='manual'?tr("手工登记"):m.data_origin||tr("未知")}</dd></div><div><dt>{tr("标称净重")}</dt><dd>{m.label_weight>0?`${m.label_weight} g`:tr("未知")}</dd></div></dl>{m.measurement&&<p>{tr("称重快照：")}{m.measurement.net_weight} g · {stamp(m.measurement.at)}{tr("，不保证此后没有消耗。")}</p>}{m.historical_baseline&&<p>{tr("历史起点：")}{m.historical_baseline.remaining_percent}% · {stamp(m.historical_baseline.at)}{tr("，仅作当时记录。")}</p>}<p>{tr("余量以接口读数与来源为准；不逐次要求报克数，不按补做切片人工扣料。")}</p></details></article>})}</div>:<div className="material-data-empty"><Package size={26}/><p>{inventory?.state==='online'?tr("没有可显示的料卷记录；不表示没有耗材。"):tr("暂时无法读取耗材台账。")}</p></div>}
 <p className="material-support-note"><Info size={16}/><span>{tr("台账中的克数/百分比是估算，不是称重结果；实际余量缺失时保持未知。Bambuddy原生自动追踪继续保留。")}</span></p></div>;
}
