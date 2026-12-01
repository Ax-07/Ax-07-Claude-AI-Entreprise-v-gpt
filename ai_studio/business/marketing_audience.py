"""Exhaustive aggregate on the native CRM snapshot, never recipient lists or legal approval."""
from datetime import date

def audience(m,tag,channel):
    counts={"sample_count":0,"excluded_count":0,"not_excluded_count":0,
            "opposed_count":0,"nonfictional_count":0,"archived_organization_count":0,
            "declared_evidence_count":0,"consent_declared_count":0,"interest_declared_count":0,
            "without_current_evidence_count":0}
    today=date.today().isoformat()
    # Existing tag semantics, but no CRM.segment LIMIT 200. No recipient is
    # returned. The caller holds the CRM transaction throughout this scan.
    if tag:
        rows=m.conn.execute("SELECT c.id,c.email,c.organization_id FROM crm_contacts c JOIN crm_tags t ON c.id=t.contact_id WHERE c.archived=0 AND t.tag=? ORDER BY c.id",(tag,))
        for row in rows:
            counts["sample_count"]+=1
            opposed=m.crm.is_suppressed(row["email"])
            nonfictional=not row["email"].endswith(".invalid")
            archived=row["organization_id"] is not None and m.crm._org_snapshot(row["organization_id"])["archived"]
            counts["opposed_count"]+=int(opposed)
            counts["nonfictional_count"]+=int(nonfictional)
            counts["archived_organization_count"]+=int(bool(archived))
            if opposed or nonfictional or archived:
                counts["excluded_count"]+=1;continue
            counts["not_excluded_count"]+=1
            # Conservative: only direct, unwithdrawn declarations with exact
            # purpose/channel, review date strictly after today. No inherited
            # consent from merged contacts; no claim that a declaration is lawful.
            bases=set()
            if channel=="email":
                bases={x[0] for x in m.conn.execute("""SELECT basis FROM crm_legal_evidence e
                    WHERE contact_id=? AND purpose='marketing' AND channel='email' AND event='record'
                    AND review_on>? AND substr(recorded_at,1,10)<=?
                    AND NOT EXISTS(SELECT 1 FROM crm_legal_evidence w WHERE w.prior_id=e.id AND w.event='withdraw')""",(row["id"],today,today))}
            consent="consent" in bases;interest="legitimate_interest" in bases
            counts["consent_declared_count"]+=int(consent)
            counts["interest_declared_count"]+=int(interest)
            counts["declared_evidence_count"]+=int(consent or interest)
            counts["without_current_evidence_count"]+=int(not(consent or interest))
    return {**counts,"complete":True,"limit":None,"possibly_truncated":False,"as_of":today,
            "evidence_status":"declared_only" if channel=="email" else "unsupported_channel",
            "authorization":False}
