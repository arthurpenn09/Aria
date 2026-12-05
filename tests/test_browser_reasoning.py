"""Context resolution, grounding, price comparisons, and API-to-browser wiring."""
import json
import sys
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import browser_planner
import llm
from browser_intent import BrowserCommand, parse_browser_command
from browser_planner import plan_browser_command, relevant_results
from handoff import HandoffEngine
from search_results import listed_price, compare_prices
import test_regressions
import test_browser_actions


def plan(**changes):
    return {**dict(action='search', url='https://www.amazon.de', query='Meditations by Marcus Aurelius',
                   language='en', sort_by='price_asc', reply=''), **changes}


class PlanningTests(unittest.IsolatedAsyncioTestCase):
    async def test_cheapest_preserves_subject_and_supplies_history_and_records(self):
        history = [{'role': 'user', 'content': 'Find Meditations by Marcus Aurelius'},
                   {'role': 'user', 'content': 'Find the cheapest version'}]
        sessions = [{'goal': 'Find Meditations by Marcus Aurelius', 'state': 'completed',
                     'result_data': json.dumps([{'title': 'Meditations', 'price': '8,18 CHF', 'url': 'https://www.amazon.de/dp/test'}])}]
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value=plan())) as model:
            result = await plan_browser_command(history, sessions, 'https://www.amazon.de/s?k=old')
        self.assertEqual(result.query, 'Meditations by Marcus Aurelius')
        self.assertEqual(result.sort_by, 'price_asc')
        self.assertEqual(result.url, 'https://www.amazon.de/')
        prompt = model.call_args.args[0]
        self.assertIn('8,18 CHF', prompt)
        self.assertIn('Find the cheapest version', prompt)
        self.assertIn('Find Meditations by Marcus Aurelius', prompt)

    async def test_unresolved_reference_and_provider_failure_do_not_search(self):
        history = [{'role': 'user', 'content': 'Find Meditations'}, {'role': 'user', 'content': 'Find the cheapest version'}]
        for mock in [AsyncMock(return_value=plan(query='the cheapest version')), AsyncMock(side_effect=RuntimeError('outage'))]:
            with patch.object(browser_planner, 'complete_json', mock):
                result = await plan_browser_command(history, [], 'https://www.amazon.de')
            self.assertEqual(result.action, 'clarify')

    async def test_no_subject_asks_directly_without_waiting_for_model(self):
        with patch.object(browser_planner, 'complete_json', AsyncMock()) as model:
            result = await plan_browser_command([{'role': 'user', 'content': 'Find the cheapest version'}], [])
        self.assertEqual(result.action, 'clarify')
        self.assertIn('Which product', result.reply)
        model.assert_not_awaited()

    async def test_format_followup_uses_history_even_before_a_browser_result(self):
        history = [{'role': 'user', 'content': 'Search Amazon for Meditations'},
                   {'role': 'user', 'content': 'Only paperback in English please'}]
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value=plan(query='Meditations English paperback'))) as model:
            result = await plan_browser_command(history, [], 'https://www.amazon.de')
        model.assert_awaited_once()
        self.assertEqual(result.query, 'Meditations English paperback')

    async def test_open_specific_observed_result_not_homepage(self):
        url = 'https://www.amazon.de/dp/second'
        sessions = [{'result_data': [{'title': 'Second edition', 'url': url}]}]
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value=plan(action='open', url=url, query=''))):
            result = await plan_browser_command([{'role': 'user', 'content': 'Open the second one'}], sessions, 'https://www.amazon.de')
        self.assertEqual(result.url, url)

    async def test_invented_product_link_is_rejected(self):
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value=plan(action='open', url='https://www.amazon.de/dp/invented'))):
            result = await plan_browser_command([{'role': 'user', 'content': 'Open the cheapest one'}], [], 'https://www.amazon.de')
        self.assertEqual(result.action, 'clarify')

    async def test_stop_and_explicit_open_work_without_model(self):
        with patch.object(browser_planner, 'complete_json', AsyncMock(side_effect=AssertionError('Must not call model'))):
            for text, action in [('stop', 'stop'), ('open amazon', 'open')]:
                result = await plan_browser_command([{'role': 'user', 'content': text}], [])
                self.assertEqual(result.action, action)

    async def test_negations_and_quotations_do_not_plan(self):
        with patch.object(browser_planner, 'complete_json', AsyncMock()) as model:
            for text in ["don't search for it", 'how do I find it?', '"find the cheapest"', 'suche nicht danach']:
                self.assertIsNone(await plan_browser_command([{'role': 'user', 'content': text}], [{'goal': 'book'}], 'https://www.amazon.de'))
            model.assert_not_called()

    def test_book_is_product_not_booking(self):
        self.assertEqual(parse_browser_command('Find me a good book on amazon').action, 'search')
        self.assertEqual(parse_browser_command('book a table on opentable').action if parse_browser_command('book a table on opentable') else None, None)
        self.assertEqual(parse_browser_command('open opentable and book a table').action, 'unsupported')

    async def test_relevance_selection_preserves_actual_prices_and_links(self):
        results = [{'title': 'Holy Bible', 'price': '1 CHF', 'url': 'https://example.com/bible'},
                   {'title': 'Meditations', 'price': '8 CHF', 'url': 'https://example.com/book'}]
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value={'indices': [1, 1]})):
            selected = await relevant_results('Meditations by Marcus Aurelius', results)
        self.assertEqual(selected, [results[1]])
        self.assertIs(selected[0], results[1])
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value={'indices': [99]})):
            with self.assertRaises(ValueError):
                await relevant_results('Meditations', results)

    async def test_structured_provider_stops_after_valid_object(self):
        closed = []
        async def provider(*args):
            try:
                yield '{"indices":'
                yield '[1]}'
                raise AssertionError('Must not read a second agent response')
            finally:
                closed.append(True)
        schema = {'type': 'object', 'properties': {'indices': {'type': 'array', 'items': {'type': 'integer'}}},
                  'required': ['indices'], 'additionalProperties': False}
        with patch.object(llm, 'stream_prompt', provider):
            self.assertEqual(await llm.complete_json('Select', schema), {'indices': [1]})
        self.assertEqual(closed, [True])
        for invalid in [{'indices': [True]}, {'indices': ['1']}, {}, {'indices': [], 'extra': 'bad'}]:
            self.assertFalse(llm.matches_schema(invalid, schema))


class PriceTests(unittest.TestCase):
    def test_currency_and_locale(self):
        for price, currency, number in [('4,45\u00a0CHF', 'CHF', '4.45'), ('€1.299,99', 'EUR', '1299.99'),
                                        ('USD 1,299.99', 'USD', '1299.99'), ("CHF 1’299.00", 'CHF', '1299.00'),
                                        ('CHF 1 299,00', 'CHF', '1299.00'), ('€9.99', 'EUR', '9.99')]:
            self.assertEqual(listed_price(price), (currency, Decimal(number)), price)
        for price in [None, '', 'from CHF 4.45', 'CHF 9.99/month', '€4.99–9.99', 'CHF 8.00 EUR 7.00', '€4.99 €9.99']:
            self.assertIsNone(listed_price(price), price)

    def test_cheapest_numeric_not_lexical_and_no_shipping_claim(self):
        results = [{'title': 'Expensive', 'price': '10,00 CHF'}, {'title': 'Cheap', 'price': '8,18 CHF'}, {'title': 'Unknown'}]
        ordered, summary = compare_prices(results)
        self.assertEqual(ordered[0]['title'], 'Cheap')
        self.assertIn('Shipping and total cost are not verified', summary)
        self.assertIn('3 matching results', summary)

    def test_different_currencies_have_separate_winners(self):
        _, summary = compare_prices([{'title': 'Franc edition', 'price': '8 CHF'}, {'title': 'Euro edition', 'price': '5 EUR'}])
        self.assertIn('each currency', summary)
        self.assertIn('Franc edition', summary)
        self.assertIn('Euro edition', summary)
        with self.assertRaises(ValueError):
            compare_prices([{'title': 'No price'}])

    def test_amazon_search_uses_resolved_query_and_real_sort(self):
        url = HandoffEngine.search_url(BrowserCommand('search', 'https://www.amazon.de', 'Meditations Marcus Aurelius', sort_by='price_asc'))
        self.assertIn('k=Meditations+Marcus+Aurelius', url)
        self.assertIn('s=price-asc-rank', url)


class ReasoningAPITests(unittest.TestCase):
    setUp = test_regressions.RegressionTests.setUp
    tearDown = test_regressions.RegressionTests.tearDown

    def test_cheapest_followup_launches_resolved_search(self):
        cid = self.client.post('/api/conversations', json={'title': 'Price comparison'}).json()['id']
        self.client.post('/api/chat', json={'conversation_id': cid, 'message': 'We are discussing Meditations by Marcus Aurelius.'})
        with patch.object(browser_planner, 'complete_json', AsyncMock(return_value=plan())), \
             patch.object(__import__('main').handoff_engine, 'create_session', AsyncMock(return_value='ho_compare')) as create:
            response = self.client.post('/api/chat', json={'conversation_id': cid, 'message': 'Find the cheapest version'})
        command = create.call_args.kwargs['command']
        self.assertEqual(command.query, 'Meditations by Marcus Aurelius')
        self.assertEqual(command.sort_by, 'price_asc')
        self.assertIn('compare prices', response.text)
        self.assertNotIn('Searching for “the cheapest version”', response.text)

    def test_stop_during_planning_prevents_late_browser_launch(self):
        import main
        import database
        cid = self.client.post('/api/conversations', json={'title': 'Stop during planning'}).json()['id']
        async def delayed_plan(*args):
            # Another request has persisted a newer stop while the model ran.
            conn = database.get_db_connection()
            with conn:
                conn.execute("INSERT INTO messages (id,conversation_id,role,content,created_at) VALUES ('newer',?,'user','stop','2999-01-01')", (cid,))
            conn.close()
            return BrowserCommand('search', 'https://www.amazon.de', 'Meditations')
        with patch.object(main, 'plan_browser_command', delayed_plan), \
             patch.object(main.handoff_engine, 'create_session', AsyncMock()) as create:
            response = self.client.post('/api/chat', json={'conversation_id': cid, 'message': 'Find Meditations'})
        create.assert_not_awaited()
        self.assertIn('replaced this browser request', response.text)


class ReasoningBrowserTests(unittest.IsolatedAsyncioTestCase):
    asyncSetUp = test_browser_actions.BrowserExecutionTests.asyncSetUp
    asyncTearDown = test_browser_actions.BrowserExecutionTests.asyncTearDown
    run_command = test_browser_actions.BrowserExecutionTests.run_command
    session = test_browser_actions.BrowserExecutionTests.session

    async def test_compare_in_real_browser_and_persist_resolved_task(self):
        sid, events = await self.run_command(BrowserCommand('search', self.url, 'frying pans', sort_by='price_asc'))
        session = self.session(sid)
        self.assertEqual(session['state'], 'completed')
        self.assertIn('Steel frying pan', session['result_summary'])
        self.assertIn('€29.99', session['result_summary'])
        self.assertEqual(json.loads(session['command_data'])['query'], 'frying pans')
        self.assertEqual(json.loads(session['command_data'])['sort_by'], 'price_asc')

    async def test_unrelated_results_never_finish_as_success(self):
        with patch('handoff.relevant_results', AsyncMock(return_value=[])):
            sid, events = await self.run_command(BrowserCommand('search', self.url, 'Meditations', sort_by='price_asc'))
        self.assertEqual(self.session(sid)['state'], 'failed')
        self.assertNotIn('session_complete', [event['event'] for event in events])
        self.assertIn('No matching results', self.session(sid)['result_summary'])

    async def test_subscription_teaser_is_not_ranked_as_free_purchase(self):
        sid, _ = await self.run_command(BrowserCommand('search', self.url, 'subscription-books', sort_by='price_asc'))
        session = self.session(sid)
        self.assertEqual(session['state'], 'completed')
        results = json.loads(session['result_data'])
        self.assertEqual(results[0]['price'], '8,18 CHF')
        self.assertEqual(results[0]['format'], 'Kindle')
        self.assertEqual(results[1]['price'], '9,99 CHF')
        self.assertNotIn('price', results[2])
        self.assertIn('(Kindle)', session['result_summary'])
