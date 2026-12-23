from decimal import Decimal

import pytest
from iso4217 import Currency

from conftest import FakeResponse
from revopay import Client, RevolutAPIException
from revopay.client import DEFAULT_TIMEOUT, REVOLUT_PRODUCTION_URL, REVOLUT_SANDBOX_URL

ORDER_ID : str = '645a7696-22f3-aa47-9c74-cbae0449cc46'
WEBHOOK_ID : str = 'f6a0e1b2-0000-4000-8000-000000000001'


class TestEnvironment:
    def test_sandbox_flag_selects_the_sandbox_host(self):
        assert Client('sk_test', sandbox=True).url == REVOLUT_SANDBOX_URL

    def test_production_is_the_default(self):
        assert Client('sk_test').url == REVOLUT_PRODUCTION_URL

    def test_secret_key_is_sent_as_a_bearer_token(self, client):
        assert client.POST_HEADERS['Authorization'] == 'Bearer sk_test_secret'

    def test_get_headers_carry_no_content_type(self, client):
        assert 'Content-Type' not in client.GET_HEADERS
        assert client.GET_HEADERS['Authorization'] == client.POST_HEADERS['Authorization']

    def test_api_version_is_pinned_on_every_request(self, client, recorder):
        client.retrieve_orders()

        assert recorder.last['headers']['Revolut-Api-Version'] == '2024-09-01'


class TestTimeout:
    def test_every_request_carries_a_timeout(self, client, recorder):
        client.retrieve_orders()

        assert recorder.last['timeout'] == DEFAULT_TIMEOUT

    def test_timeout_is_configurable(self, recorder):
        Client('sk_test', timeout=1.5).retrieve_orders()

        assert recorder.last['timeout'] == 1.5

    def test_timeout_can_be_disabled_explicitly(self, recorder):
        Client('sk_test', timeout=None).retrieve_orders()

        assert recorder.last['timeout'] is None


class TestMinorUnits:
    def test_converts_major_to_minor_units(self, client):
        assert client._to_minor_units(Decimal('10.50'), Currency.eur) == 1050

    # Floats whose binary expansion falls just below the exact value, so that
    # int(100 * amount) truncates a minor unit away. 4586 of the first 100000
    # cent amounts behave this way.
    @pytest.mark.parametrize('amount, minor', [(0.29, 29), (1.15, 115), (2.01, 201), (8.70, 870)])
    def test_a_float_does_not_lose_a_minor_unit(self, client, amount, minor):
        assert client._to_minor_units(amount, Currency.eur) == minor

    def test_honours_a_currency_without_minor_units(self, client):
        assert client._to_minor_units(1500, Currency.jpy) == 1500

    def test_honours_a_currency_with_three_decimals(self, client):
        assert client._to_minor_units(Decimal('1.234'), Currency.kwd) == 1234

    def test_rounds_half_up_below_a_minor_unit(self, client):
        assert client._to_minor_units(Decimal('10.555'), Currency.eur) == 1056


class TestRequestHandling:
    def test_an_error_status_raises_revolut_api_exception(self, client, recorder):
        recorder.queue(FakeResponse(401, {'message': 'Unauthorized'}))

        with pytest.raises(RevolutAPIException) as error:
            client.retrieve_orders()

        assert '401' in str(error.value)
        assert 'Unauthorized' in str(error.value)

    def test_an_error_without_a_message_still_raises(self, client, recorder):
        recorder.queue(FakeResponse(500, {}))

        with pytest.raises(RevolutAPIException) as error:
            client.retrieve_orders()

        assert 'Unknown' in str(error.value)

    def test_an_empty_body_is_not_an_error(self, client, recorder):
        # A successful DELETE answers '204 No Content'
        recorder.queue(FakeResponse(204))

        assert client._request('DELETE', '/api/1.0/webhooks/x', headers=client.DELETE_HEADERS) == {}

    def test_a_non_json_body_raises(self, client, recorder):
        recorder.queue(FakeResponse(200, content=b'<html>gateway</html>'))

        with pytest.raises(Exception, match='Failed to decode JSON response'):
            client.retrieve_orders()


class TestOrders:
    def test_create_order_sends_the_amount_in_minor_units(self, client, recorder):
        recorder.queue(FakeResponse(200, {'id': ORDER_ID}))

        order = client.create_order(Decimal('10.50'), Currency.eur, 'https://example.com/thanks')

        assert order.id == ORDER_ID
        assert recorder.last['method'] == 'POST'
        assert recorder.last['url'] == REVOLUT_SANDBOX_URL + '/api/orders'
        assert recorder.last['json'] == {
            'amount': '1050',
            'currency': 'EUR',
            'redirect_url': 'https://example.com/thanks',
        }

    def test_retrieve_fetches_the_order(self, client, recorder):
        recorder.queue(FakeResponse(200, {'id': ORDER_ID}), FakeResponse(200, {'id': ORDER_ID, 'state': 'pending'}))

        order = client.create_order(1, Currency.eur, 'https://example.com')

        assert order.retrieve()['state'] == 'pending'
        assert recorder.last['method'] == 'GET'
        assert recorder.last['url'].endswith(f'/api/orders/{ORDER_ID}')

    def test_cancel_cancels_a_pending_order(self, client, recorder):
        recorder.queue(
            FakeResponse(200, {'id': ORDER_ID}),                      # create
            FakeResponse(200, {'id': ORDER_ID, 'state': 'pending'}),  # retrieve inside cancel
            FakeResponse(200, {'id': ORDER_ID, 'state': 'cancelled'}) # cancel
        )

        order = client.create_order(1, Currency.eur, 'https://example.com')

        assert order.cancel() is True
        assert recorder.last['method'] == 'POST'
        assert recorder.last['url'].endswith(f'/api/orders/{ORDER_ID}/cancel')

    def test_cancel_leaves_a_completed_order_alone(self, client, recorder):
        recorder.queue(
            FakeResponse(200, {'id': ORDER_ID}),
            FakeResponse(200, {'id': ORDER_ID, 'state': 'completed'})
        )

        order = client.create_order(1, Currency.eur, 'https://example.com')

        assert order.cancel() is False
        assert len(recorder.calls) == 2 # No cancel request was sent

    def test_retrieve_orders_maps_every_entry(self, client, recorder):
        recorder.queue(FakeResponse(200, [{'id': 'one'}, {'id': 'two'}]))

        assert [order.id for order in client.retrieve_orders()] == ['one', 'two']
        assert 'Content-Type' not in recorder.last['headers']


class TestWebhooks:
    def test_create_webhook_serializes_the_events(self, client, recorder):
        recorder.queue(FakeResponse(200, {
            'id': WEBHOOK_ID,
            'url': 'https://example.com/webhook',
            'events': ['ORDER_COMPLETED'],
            'signing_secret': 'wsk_secret',
        }))

        webhook = client.create_webhook(
            'https://example.com/webhook',
            [Client.Webhook.Events.ORDER_COMPLETED, Client.Webhook.Events.ORDER_AUTHORISED],
        )

        assert webhook.signing_secret == 'wsk_secret'
        assert recorder.last['json'] == {
            'url': 'https://example.com/webhook',
            'events': ['ORDER_COMPLETED', 'ORDER_AUTHORISED'],
        }

    def test_delete_sends_authorization_only(self, client, recorder):
        recorder.queue(FakeResponse(204))

        Client.Webhook(client, {'id': WEBHOOK_ID}).delete()

        assert recorder.last['method'] == 'DELETE'
        assert recorder.last['url'].endswith(f'/api/1.0/webhooks/{WEBHOOK_ID}')
        assert 'Content-Type' not in recorder.last['headers']
        assert 'Authorization' in recorder.last['headers']

    def test_update_keeps_the_current_events(self, client, recorder):
        webhook = Client.Webhook(client, {'id': WEBHOOK_ID, 'events': ['ORDER_COMPLETED']})

        webhook.update('https://example.com/new')

        assert recorder.last['method'] == 'PUT'
        assert recorder.last['json'] == {
            'url': 'https://example.com/new',
            'events': ['ORDER_COMPLETED'],
        }

    def test_retrieve_webhooks_maps_every_entry(self, client, recorder):
        recorder.queue(FakeResponse(200, [
            {'id': 'one', 'url': 'https://example.com/a', 'events': ['ORDER_COMPLETED']},
            {'id': 'two', 'url': 'https://example.com/b', 'events': ['ORDER_CANCELED']},
        ]))

        webhooks = client.retrieve_webhooks()

        assert [webhook.id for webhook in webhooks] == ['one', 'two']
        assert webhooks[1].events == ['ORDER_CANCELED']

    def test_every_documented_event_is_available(self):
        assert {event.value for event in Client.Webhook.Events} == {
            'ORDER_COMPLETED',
            'ORDER_AUTHORISED',
            'ORDER_CANCELED',
        }
