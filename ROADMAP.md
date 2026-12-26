# What comes next

No dates. This is a list of directions, not a closed plan: everybody is welcome to build whatever they want, and an [issue](../../issues) can change the order.

## In the first release

- [x] Works with the answers of kinds of PCs that it has never met
- [x] Themes, and 3D models that can be replaced
- [x] A demonstration in the browser
- [x] An installer and a ZIP, tried on a clean Windows
- [x] The first release built by GitHub from the source, so that nobody has to trust a file from somebody's PC

## More devices

- **More real Windows PCs:** Windows 11, Ryzen, Radeon, Intel Arc, laptops, and PCs with more than one graphics card. Only one Intel and GeForce desktop on Windows 10 has been tried for real so far. [A hardware report takes two clicks](docs/improve.md#your-pc-is-not-shown-well-send-a-report)
- **More motherboards and 3D models:** real sensor names in `boards/`, and models of real boards, cases and laptops
- **Other systems and devices:** Mac, Linux, home servers, NAS boxes and single-board computers. The page, the history and the colours already work anywhere; [only the hardware side is tied to Windows](docs/faq.md#mac-linux-android)

## Mobile and IoT

- **Phones, tablets and small screens:** viewing your PC comfortably on mobile, an app for Android or iPhone, or a spare phone or tiny screen on the desk or inside the case, with [a careful way to reach the PC](docs/faq.md#can-i-watch-my-pc-from-my-phone) without exposing your list of programs to the network
- **IoT devices and sensors of all kinds:** room thermometers, smart plugs and power meters, water-cooling controllers, 3D printers, microcontrollers such as ESP32, and anything else that measures or reacts to heat. Bring external readings in (starting from [small files in `data/own/`](docs/hack.md#a-sensor-of-your-own-without-code)) or send the PC's heat out to screens, lamps and gadgets
- **Home automation and dashboards:** readings in the form that Home Assistant, Prometheus and MQTT tools take. [A good first thing to build](docs/hack.md#things-somebody-should-build)

## Also on the list

- `winget install`
- An option to start the sensor reader without a Windows prompt every time
- Other languages, from people who speak them
- A small picture to share, with the heat of your PC and without the names of your programs
- Signed files, if there is a way to do that for a free project

## Build whatever you want

Everyone is welcome to build whatever they want here. Add support for a device, connect a sensor or an IoT gadget, build a mobile view, or [give a copy another name](docs/hack.md#give-it-another-name) and take it in a direction of your own. There is nobody to ask for permission, and the licence is [MIT](LICENSE).

If others can use what you made, [send it](CONTRIBUTING.md) or show it in an [issue](../../issues). If you are starting something larger, open an issue and say hello, so that two people do not build the same half.

## Not planned

- **Fan and voltage control.** The part with administrator rights only reads.
- **An account, a cloud, telemetry.** Nothing leaves the PC unless you send it yourself.
- **RGB.** Other programs do it, and it is already warm enough in here.
