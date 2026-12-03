# Communications

Drafts only: Claude drafts, the user reviews, rewrites if they wish, and sends. With `outbound: ask` a draft goes out only when the user says so for that message; with `outbound: resume_only` every message stays a draft. Every fact in a message comes from a claims row; a fact that is not there becomes `[NEEDS INPUT: …]`. No visa detail beyond what the template says. Log each message the user sends with `python3 engine/ct.py add interactions contact_id=<id> kind=message summary="<what was sent>"`.

## 1. DSO email (about the timeline before an offer or a start date)
> Hello [name],
>
> I am on [status] through [school or program], and my work authorization ends on [authorization end date]. I am applying for [title] roles and expect offers for start dates around [start date]. Could you confirm what I must report, and by when, if I change employers or my employment status? Is there anything I should file before [date]?
>
> Thank you,
> [your name]

## 2. Immigration attorney consult brief (one page or less)
> Purpose: a consult on [question in one line].
>
> Current status: [status], authorized until [authorization end date]. Counted against the H-1B cap before: [yes or no].
> Route: [cap-subject, cap-exempt, or both].
> Role under discussion: [title] at [company], job code [SOC], wage level [level], start [start date].
> Questions: 1. [question] 2. [question] 3. [question]
> Documents I can bring: [list].

## 3. Referral ask (under 120 words)
> Hi [name], I hope [a true, specific detail about them or a shared connection]. I am applying for [title] at [company] ([link]). My [one claim that matches the role's top ask] fits what the team needs. Would you be open to referring me, or telling me who the right contact is? I can send a short summary and my resume. Thank you either way.

## 4. Recruiter note (300 characters or fewer)
> Hello [name], I applied for [title] at [company] ([link]). My [one matching claim] fits the role's [top ask]. Could we talk briefly this week?

## 5. Recruiter email (150 to 250 words)
> Subject: [title] application, [your name]
>
> Hello [name],
>
> I applied for [title] ([link]) and wanted to introduce myself. Three points from the posting, and where my work matches:
>
> - [ask 1]: [claim]
> - [ask 2]: [claim]
> - [ask 3]: [claim]
>
> [One sentence on why this company, from the posting or the company's own pages.]
>
> I would welcome a short call. My resume is attached.
>
> Best regards,
> [your name]

## 6. First recruiter call script
> Opening (15 seconds): [present role and one result from claims], and why [company].
>
> Fit: [the two asks from the posting that match best, each with its claim].
>
> If asked about sponsorship, cap-subject route: "I will need H-1B sponsorship. [Company] has sponsored this kind of role before, and I can share the timeline that works for registration."
> If asked about sponsorship, cap-exempt route: "I will need H-1B sponsorship. As [company] may be cap-exempt, the petition could be filed without the lottery; could you confirm that with your immigration team?"
>
> Pay: "I am looking for a salary in line with the role and the prevailing wage for [title] in [area]." Give a number only after they do, or from the user's own floor.
>
> Close: ask for the next step, who decides, and when.

## 7. Follow-up (5 business days after applying or after a call)
> Hello [name], I am following up on [title] at [company] ([link]). I remain very interested, and since we last spoke I [a new true detail, or leave out]. Is there anything more I can send?

## 8. Thank-you (same day as the interview)
> Hello [name], thank you for the time today on [title]. I enjoyed the discussion of [topic they raised], and it made me more interested in [what the team does]. [One line connecting a claim to that topic.] I look forward to the next step.

## 9. Offer stage: sponsorship terms in writing
> Hello [name], thank you for the offer for [title]. Before I sign, could you confirm in writing:
>
> 1. The job code ([SOC]) and wage level ([level]) the company will use.
> 2. That the company will [register me in the next H-1B registration (cap-subject) or file the H-1B petition (cap-exempt)], and by when.
> 3. Who pays the legal and filing fees.
> 4. What happens to the offer if I am not selected in the registration (cap-subject only).
>
> Thank you,
> [your name]
