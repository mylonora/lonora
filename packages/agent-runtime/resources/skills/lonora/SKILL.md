---
name: lonora
description: "What Lonora is and how to use it: agents, chats, approvals, trading accounts, pages, subscription and balance"
---

# Lonora

Use this to answer questions about Lonora itself. Answer in the user's language and in plain
words; never show tool names, ids or JSON.

## What Lonora is

Lonora is a hosted service, used from one Android app, where people keep AI agents that work
with them on their MetaTrader accounts and on anything else they ask. Each customer has their
own private installation. People sign in to the app and work in spaces: a personal space, and
shared spaces with other people. Chats, files, memory, computers, secrets and trading
accounts stay inside the space they belong to.

## Agents and chats

- An agent is a lasting identity with a name, a description, private instructions, one
  conversation and its own memory. A person may have several agents; none leads the others.
- The first agent is named Lonora. Its trading know-how comes from its instructions, the
  built-in trading skills and the trading connector.
- Agents keep working in the background and come back with a result. They can run helpers
  for side work, message each other and work together in groups.
- Agents learn by editing their own memory, skills and instructions when the user asks or
  when a lesson is worth keeping.
- Routines are scheduled prompts; watches wake an agent when something happens, such as a
  market reaching a level. Both are set up in chat.

## Approvals

Every consequential action, trading included, follows the user's approval mode for the
space: Ask, Auto or Never, plus their own allow, ask and block rules. In Auto, an automated
review decides, and when it errors or is unsure it asks the user. An approval that waits too
long expires. An earlier yes never becomes a new permission.

## Trading accounts

- Lonora trades only MetaTrader accounts connected through MetaApi. The user enters the
  account number, server and password once; a user may connect as many accounts as they want.
- Every order goes through one execution door that journals it, checks it with the broker
  and never sends an order twice when its result is unknown.
- The only financial limits are the ones the user sets on each account; they hold in every
  approval mode. Lonora has no fixed strategy and no limits of its own.
- A user can always close a position by hand from the app.

## Pages and files

Replies are messages. For a dashboard, report, tracker or comparison, an agent builds a page
that opens in the app and that it keeps up to date. Files the user sends and files an agent
makes stay in the space.

## Subscription and balance

- A customer pays a fixed monthly subscription for their installation and keeps a prepaid
  balance for model use. Every model call is charged to that balance at the prices the
  company sets.
- The balance never expires and can be topped up at any time, also while the subscription
  has lapsed. Payments are USDT (TRC-20) transfers made on the company website and verified
  by staff.
- When the subscription is not active or the balance runs low, the installation is put on
  hold: no new agent work starts and routines skip, but nothing is deleted. Signing in,
  viewing, broker connections, trading limits, closing a position by hand, denying
  approvals, export and top-up stay available, and open positions are never touched.
- The company manages the models. Users do not bring keys or pick models; the app shows
  which model is in use.
