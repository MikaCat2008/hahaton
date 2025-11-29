from __future__ import annotations

import os
from asyncio import Lock, Event, CancelledError
from collections import defaultdict

from aiogram import F, Bot, Dispatcher
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import ReplyKeyboardBuilder, InlineKeyboardBuilder

token = "8426566590:AAGvvQjnITsfvRtz_hP9AHzHpc23Lj0or_c"
next_question_id = 0
next_answer_id = 0


class FSList:
    db: FSDatabase
    path: str
    data: list[list[str]]

    def __init__(self, db: FSDatabase, path: str, data: list) -> None:
        self.db = db
        self.path = path
        self.data = data
    
    async def __aenter__(self) -> FSList:
        await self.db.lock.acquire()
        
        return self
    
    async def __aexit__(self, _0, _1, _2) -> None:
        self.db.save(self.path, self.data)
        self.db.lock.release()


class FSDatabase:
    lock: Lock

    def __init__(self) -> None:
        self.lock = Lock()

    def list(self, path: str) -> FSList:
        data = [
            [
                element.decode()
                for element in open(path + "/" + file_path, "rb").read().split(b"\x00")
            ]
            for file_path in os.listdir(path)
        ]
        
        return FSList(self, path, data)

    def save(self, path: str, data: list[list[str]]) -> None:
        os.system(f"rmdir \"{path}\" /s /q")
        os.system(f"mkdir \"{path}\"")

        for i, value in enumerate(data):
            with open(f"{path}/{i}", "wb") as f:
                f.write(b"\x00".join(element.encode() for element in value))


db = FSDatabase()
bot = Bot(token=token)
dp = Dispatcher()
events: dict[int, Event] = defaultdict(Event)
messages: dict[int, Message] = {}


async def next_message(message: Message) -> Message:
    events[message.from_user.id].clear()
    await events[message.from_user.id].wait()
    events[message.from_user.id].clear()

    message = messages[message.from_user.id]

    if message is None:
        raise CancelledError

    return message


async def release_message(message: Message) -> Message:
    events[message.from_user.id].set()
    messages[message.from_user.id] = None


def kb_menu() -> ReplyKeyboardBuilder:
    kb = ReplyKeyboardBuilder()

    kb.button(text="задати питання")
    kb.button(text="задані питання")
    kb.button(text="ярикове поле")
    kb.button(text="реактивний палець")
    kb.button(text="профіль")

    kb.adjust(2)

    return kb.as_markup(resize_keyboard=True)


@dp.startup()
async def on_startup() -> None:
    global next_question_id, next_answer_id

    _debug_list: list[list[str]] = None

    async with db.list("./database/info") as info_list:
        if info_list.data:
            info = info_list.data[0]
            next_question_id = int(info[0])
            next_answer_id = int(info[1])
        else:
            info_list.data.append([
                str(next_question_id), 
                str(next_answer_id)
            ])

    async with db.list("./database/debug") as debug_list:
        _debug_list = debug_list.data.copy()

    for value in _debug_list:
        await bot.send_message(int(value[0]), "бот запущен", reply_markup=kb_menu())


@dp.shutdown()
async def on_shutdown() -> None:
    global next_question_id
    
    _debug_list: list[list[str]] = None

    async with db.list("./database/debug") as debug_list:
        _debug_list = debug_list.data.copy()

    for value in _debug_list:
        await bot.send_message(int(value[0]), "бот вьіключен")


@dp.message(F.text == "/start")
async def start(message: Message) -> None:
    await release_message(message)
    await message.answer("ку", reply_markup=kb_menu())

    async with db.list("./database/users") as users:
        if not list(filter(lambda x: x[0] == str(message.from_user.id), users.data)):
            users.data.append([
                str(message.from_user.id),
                str(0)
            ])


@dp.message(F.text == "/debug")
async def debug(message: Message) -> None:
    async with db.list("./database/debug") as debug_list:
        user_id = str(message.from_user.id)

        if not list(filter(lambda x: x[0] == user_id, debug_list.data)):
            debug_list.data.append([user_id])


@dp.message(F.text == "задати питання")
async def ask_question(message: Message) -> None:
    global next_question_id

    await release_message(message)

    kb = ReplyKeyboardBuilder()

    kb.button(text="СКАСУВАТИ")

    await message.answer(
        "напиши тему питання",
        reply_markup=kb.as_markup(resize_keyboard=True)
    )

    message = await next_message(message)

    if message.text == "СКАСУВАТИ":
        await message.answer("скасовано", reply_markup=kb_menu())

        return

    theme = message.text

    kb = ReplyKeyboardBuilder()

    kb.button(text="ВІДПРАВИТИ")
    kb.button(text="СКАСУВАТИ")

    await message.answer(
        "тепер напиши всі подробиці твого питання(можеш додати фото/відео/аудіо) "
        "та натисни кнопку ВІДПРАВИТИ",
        reply_markup=kb.as_markup(resize_keyboard=True)
    )

    message_ids: list[int] = []
    
    while 1:
        message = await next_message(message)

        if message.text == "ВІДПРАВИТИ":
            break
        elif message.text == "СКАСУВАТИ":
            await message.answer("скасовано", reply_markup=kb_menu())

            return

        message_ids.append(message.message_id)

    if message_ids:
        async with db.list("./database/questions") as questions:
            questions.data.append([
                str(message.from_user.id), 
                str(next_question_id),
                theme, 
                " ".join(map(str, message_ids))
            ])

        async with db.list("./database/info") as info_list:
            next_question_id += 1
            info_list.data[0][0] = str(next_question_id)

        await message.answer("вітаю! скоро ви отримаєте відповідь", reply_markup=kb_menu())
    else:
        await message.answer("деталей немає, скасовано", reply_markup=kb_menu())


@dp.message(F.text == "задані питання")
async def get_questions(message: Message) -> None:
    await release_message(message)

    _questions: list[list[str]]

    async with db.list("./database/questions") as questions:
        _questions = questions.data.copy()

    _questions = _questions[:10]
    text = []

    for i, question in enumerate(_questions):
        question_id = question[1]
        theme = question[2]

        text.append(
            f"{i + 1}. {theme}\n"
            f"Відповісти: /answer_{question_id}\n"
            f"Перегнути відповіді: /show_{question_id}"
        )

    await message.answer("\n\n".join(text))


@dp.message(F.text.startswith("/answer_"))
async def answer_question(message: Message) -> None:
    global next_answer_id

    await release_message(message)

    question_id = message.text[8:]

    async with db.list("./database/questions") as questions:
        question = next(filter(lambda x: x[1] == question_id, questions.data))

    user_id = question[0]
    theme = question[2]
    message_ids = map(int, question[3].split())

    await message.answer(f"тема питання: {theme}\nдеталі:")    
    await bot.copy_messages(message.chat.id, user_id, message_ids)

    kb = ReplyKeyboardBuilder()

    kb.button(text="ВІДПОВІСТИ")
    kb.button(text="СКАСУВАТИ")

    await message.answer(
        "тепер напиши відповіть(можеш додати фото/відео/аудіо) "
        "та натисни кнопку ВІДПОВІСТИ",
        reply_markup=kb.as_markup(resize_keyboard=True)
    )

    message_ids: list[int] = []
    
    while 1:
        message = await next_message(message)

        if message.text == "ВІДПОВІСТИ":
            break
        elif message.text == "СКАСУВАТИ":
            await message.answer("скасовано", reply_markup=kb_menu())

            return

        message_ids.append(message.message_id)

    if message_ids:
        async with db.list("./database/answers") as answers:
            answers.data.append([
                str(message.from_user.id), 
                question_id,
                str(next_answer_id),
                " ".join(map(str, message_ids)),
                str(int(False))
            ])

        async with db.list("./database/info") as info_list:
            next_answer_id += 1
            info_list.data[0][1] = str(next_answer_id)

        await message.answer("дякуємо за вашу відповідь", reply_markup=kb_menu())
        await bot.send_message(
            user_id, 
            f"хтось відповів на ваше питання з темою: {theme}\n"
            f"переглянути: /showanswer_{next_answer_id - 1}"
        )
    else:
        await message.answer("порожня відповідь, скасовано", reply_markup=kb_menu())


@dp.message(F.text.startswith("/show_"))
async def show_answers(message: Message) -> None:
    await release_message(message)

    question_id = message.text[6:]

    _answers: list[list[str]]

    async with db.list("./database/answers") as answers:
        _answers = answers.data.copy()

    _answers = [answer for answer in _answers if answer[1] == question_id][:5]
    text = []

    if _answers:
        for i, answer in enumerate(_answers):
            answer_id = answer[2]
            is_useful = bool(answer[4])

            text.append(
                f"{i + 1}. відповідь\n" +
                ("автор помітив цю відповідь корисною!\n" if is_useful else "") + 
                f"Переглянути відповідь: /showanswer_{answer_id}"
            )

        await message.answer("\n\n".join(text))
    else:
        await message.answer("на це питання ще ніхто не відповів")


@dp.message(F.text.startswith("/showanswer_"))
async def show_answer(message: Message) -> None:
    await release_message(message)

    answer_id = message.text[12:]

    async with db.list("./database/answers") as answers:
        answer = next(filter(lambda x: x[2] == answer_id, answers.data))

    async with db.list("./database/questions") as questions:
        question = next(filter(lambda x: x[1] == answer[1], questions.data))

    user_id = question[0]
    message_ids = map(int, answer[3].split())
    is_useful = bool(int(answer[4]))

    if is_useful:
        await message.answer("автор помітив цю відповідь як корисну!")

    await bot.copy_messages(message.chat.id, answer[0], message_ids)

    if message.chat.id == int(user_id) and not int(answer[4]):
        kb = InlineKeyboardBuilder()

        kb.button(text="так", callback_data="yes" + answer_id)
        kb.button(text="ні", callback_data="no" + answer_id)

        kb.adjust(2)

        await message.answer(f"чи була корисна ця відповідь?", reply_markup=kb.as_markup(resize_keyboard=True))


@dp.callback_query(F.data.startswith("yes"))
async def inline_yes(callback: CallbackQuery) -> None:
    await callback.message.delete()

    answer_id = callback.data[3:]

    async with db.list("./database/answers") as answers:
        answer = next(filter(lambda x: x[2] == answer_id, answers.data))

        if int(answer[4]):
            return
        
        answer[4] = str(int(True))

    user_id = answer[0]

    async with db.list("./database/users") as users:
        user = next(filter(lambda x: x[0] == user_id, users.data))
        user[1] = str(int(user[1]) + 1)

    await bot.send_message(user_id, "вітаємо, хтось помітив вашу відповідь правильною! +доп бал")


@dp.callback_query(F.data.startswith("no"))
async def inline_no(callback: CallbackQuery) -> None:
    await callback.message.delete()

    answer_id = callback.data[2:]

    async with db.list("./database/answers") as answers:
        answers.data = [value for value in answers.data if value[2] != answer_id]


@dp.message(F.text == "ярикове поле")
async def yarikove_pole(message: Message) -> None:
    await release_message(message)
    await message.answer("ця функція ще не працбює ;(")


@dp.message(F.text == "реактивний палець")
async def reactivniy_palec(message: Message) -> None:
    await release_message(message)
    await message.answer("ця функція ще не працбює ;(")


@dp.message(F.text == "профіль")
async def profile(message: Message) -> None:
    await release_message(message)
    
    async with db.list("./database/users") as users:
        user = next(filter(lambda x: x[0] == str(message.from_user.id), users.data))
    
    balance = int(user[1])

    await message.answer(
        "ваш профіль:\n"
        f"доп бали: {balance}"
    )


@dp.message()
async def on_message(message: Message) -> None:
    events[message.from_user.id].set()
    messages[message.from_user.id] = message


dp.run_polling(bot)
