"""Reconcile reviewed input changes once, preserving private rejection evidence."""
from html.parser import HTMLParser
import copy
import hashlib
import os
from government_translation_repairs import digest
from government_copy_contract import unsupported_copy_artifacts, copy_fact_issues


class AssignmentList(HTMLParser):
    """Swedish assignments sometimes put the named recipients outside the body."""
    def __init__(self):
        super().__init__()
        self.heading = None
        self.label = ''
        self.active = False
        self.entries = []
        self.blocks = []

    def handle_starttag(self, tag, attrs):
        if tag == 'h2':
            self.heading = []
            self.label = ''
        elif tag == 'ul':
            classes = (dict(attrs).get('class') or '').split()
            self.active = bool(self.label and 'list--compact' in classes)
            self.entries = []
        elif tag == 'li' and self.active:
            self.entries.append([])
        elif tag in ('aside', 'nav', 'footer', 'address', 'script', 'style', 'a'):
            self.active = False
            self.label = ''

    def handle_data(self, data):
        if self.heading is not None:
            self.heading.append(data)
        elif self.active and self.entries:
            self.entries[-1].append(data)

    def handle_endtag(self, tag):
        if tag == 'h2' and self.heading is not None:
            title = ' '.join(''.join(self.heading).split())
            self.heading = None
            if title.casefold().startswith('uppdraget avser följande '):
                self.label = title
        if tag == 'ul':
            names = [' '.join(''.join(parts).split()) for parts in self.entries]
            if self.active and names and all(names):
                self.blocks.append(self.label + ' ' + '; '.join(names))
            self.active = False
            self.label = ''


def complete_assignment(body, article):
    parser = AssignmentList()
    parser.feed(body)
    parser.close()
    for block in dict.fromkeys(parser.blocks):
        if block.split(';')[0] not in article and block.partition(':')[0] not in article:
            article += ' ' + block
    return article


def stage_inputs(items, reviews, read_source):
    from collect_government_news import publisher_english_summary_key, translation_chunks
    staged = []
    for review in reviews:
        row = items.get(review['id'])
        if (review.get('review_origin') != 'source_reviewed_agent' or not row
                or row.get('classification_status') != 'needs_review'
                or row.get('classification_error') != 'unsupported_generated_copy_artifact'
                or any(row.get(k) for k in ('human_reviewed','source_reviewed','withhold_reason',
                    'model_evaluation_hold','source_revision_pending','classification_failure_history'))
                or row.get('url') != review['url'] or digest(row) != review['input_sha256']):
            continue
        d = row['classification_diagnostics']
        if d.get('policy_denial') or digest(d['request']) != d['request_sha256']:
            continue
        native = row['text']
        checkpoint = copy.deepcopy(row.get('translation_checkpoint') or {})
        if review.get('revised_sha256'):
            if row['country_code'] != 'SE' or d['stage'] != 'topic_review':
                continue
            try:
                revised = read_source(copy.deepcopy(row))
            except (OSError, ValueError, RuntimeError) as error:
                print('Deferred source check', row['id'], type(error).__name__)
                continue
            sha = hashlib.sha256(revised.encode()).hexdigest()
            if (sha != review['revised_sha256'] or not revised.startswith(native + ' ')
                    or sha in checkpoint.get('source_revision_history', {})):
                continue
            checkpoint.setdefault('source_revision_history', {})[sha] = {
                'source_url':row['url'], 'native_source':revised,
                'previous_item':copy.deepcopy(row), 'review_sha256':digest(review)}
            checkpoint['source_revision_current'] = sha
            row.update(text=revised,source_revision_pending=True,source_revision_sha256=sha,
                       source_text_sha256=sha,source_text_chars=len(revised),
                       ai_announcement={'status':'unverified','reason':'source_revision_pending'})
            for field in ('english_translation','english_summary','ai_announcement_review_version'):
                row.pop(field, None)
        else:
            result = dict(d['rejected_output'])
            summary = review['summary']
            if (d['source_text'] != native or d['copy_issues'] != [
                    {'field':'short_english_summary','artifact':'summary_exceeds_45_words'}]
                    or len(result['short_english_summary'].split()) <= 45
                    or not 1 <= len(summary.split()) <= 45):
                continue
            result['short_english_summary'] = summary
            if unsupported_copy_artifacts(native,result) or copy_fact_issues(native,result):
                continue
            if d['stage'] == 'summary' and row.get('english_translation') == native:
                key = publisher_english_summary_key(native)
                if checkpoint != {key:{'pending':True}}:
                    continue
            elif (d['stage'] == 'translation' and not checkpoint
                  and translation_chunks(native) == [native] and result.get('english_translation')):
                model = os.getenv('GOVERNMENT_MODEL','gpt-6-luna')
                if model != d['request']['model']:
                    continue
                key = hashlib.sha256((model+'\ntranslation-v2\n'+native).encode()).hexdigest()
            else:
                continue
            checkpoint['source_bound_rejected_translation_previous'] = {
                'source_sha256':hashlib.sha256(native.encode()).hexdigest(),
                'review_sha256':digest(review),'original_checkpoint':copy.deepcopy(checkpoint),
                'classification_error':row['classification_error'],'original_diagnostics':d}
            checkpoint[key] = result
        row.update(translation_checkpoint=checkpoint,classification_status='pending_classification')
        row.pop('classification_diagnostics')
        row.pop('classification_error')
        staged.append(row['id'])
    return staged
