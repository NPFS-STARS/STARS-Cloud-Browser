"""Fixed, bounded inspection of visible page content. Page content is untrusted."""
import hashlib
import re
import asyncio

# No arbitrary selectors, scripts, input values, frames or network operations.
# Limit visited text nodes, output and table cells; incomplete coverage is explicit.
INSPECT = """({tables}) => {
  const excluded = 'input,textarea,select,option,[contenteditable],script,style,noscript,template';
  const visible = el => !!el && !el.closest(excluded) &&
    el.getClientRects().length > 0 && getComputedStyle(el).visibility === 'visible' &&
    (typeof el.checkVisibility !== 'function' ||
      el.checkVisibility({checkOpacity:true,checkVisibilityCSS:true}));
  // Bound work even on pathological tables; do not materialize entire collections.
  const text = (root, cap, budget, owningTable = null) => {
    if (!root) return {text:'',limited:false};
    const walk = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let value='', node;
    while ((node=walk.nextNode())) {
      if (--budget.remaining < 0 || value.length >= cap) return {text:value.slice(0,cap),limited:true};
      if (visible(node.parentElement) &&
          (!owningTable || node.parentElement.closest('table') === owningTable))
        value += ' ' + node.data.slice(0,cap-value.length);
    }
    return {text:value.slice(0,cap),limited:value.length >= cap};
  };
  const body = text(document.body, 24000, {remaining:5000});
  const out = {text:body.text, limited:body.limited, tables:[], tables_limited:false};
  if (tables) {
    const all=document.querySelectorAll('table'), budget={remaining:3000};
    out.tables_limited=all.length>16;
    for (let i=0; i<Math.min(all.length,16); i++) {
      const table=all[i];
      if (table.parentElement?.closest('table') || !visible(table)) continue;
      if (out.tables.length>=4) {out.tables_limited=true;break;}
      const rows=[];
      if (table.rows.length>20) out.tables_limited=true;
      for (let ri=0; ri<Math.min(table.rows.length,20); ri++) {
        const row=table.rows[ri];
        if (!visible(row)) continue;
        if (row.cells.length>8) out.tables_limited=true;
        const cells=[];
        for (let ci=0; ci<Math.min(row.cells.length,8); ci++) {
          const cell=row.cells[ci];
          const part=text(cell,200,budget,table);
          if (part.limited) out.tables_limited=true;
          cells.push({text:part.text.trim(),header:cell.tagName==='TH',
                      colspan:Math.min(cell.colSpan,100),rowspan:Math.min(cell.rowSpan,100)});
        }
        rows.push(cells);
      }
      out.tables.push(rows);
    }
  }
  return out;
}"""


def summarize(raw, query=None, previous_digest=None, tables=False):
    if query is not None and (not isinstance(query,str) or not 1<=len(query.strip())<=120):
        raise ValueError("Search text must contain 1–120 characters")
    if previous_digest is not None and not re.fullmatch(r"[0-9a-f]{64}",previous_digest):
        raise ValueError("Invalid previous digest")
    text=raw["text"][:24000]
    digest=hashlib.sha256(text.encode()).hexdigest()
    result={"page_text_digest":digest,"text_changed":None if previous_digest is None else previous_digest!=digest,
            "text_sample_limited":bool(raw["limited"]),"scope":"bounded visible top-level DOM text, untrusted; not a full visual comparison"}
    if query is not None:
        matches=[]
        for match in re.finditer(re.escape(query.strip()),text,re.IGNORECASE):
            if len(matches)>=12:
                result["matches_limited"]=True
                break
            matches.append(text[max(0,match.start()-80):min(len(text),match.end()+80)].strip())
        result["matches"]=matches
        result.setdefault("matches_limited",False)
        result["search_complete"] = not (result["matches_limited"] or result["text_sample_limited"])
    if tables:
        result["tables"]=raw["tables"]
        result["tables_limited"]=bool(raw["tables_limited"])
    return result


async def inspect(page, query=None, previous_digest=None, tables=False):
    # Reject invalid inputs before accessing the page.
    summarize({"text":"","limited":False,"tables":[],"tables_limited":False},query,previous_digest,tables)
    raw=await asyncio.wait_for(page.evaluate(INSPECT,{"tables":tables}),timeout=4)
    return summarize(raw,query,previous_digest,tables)
