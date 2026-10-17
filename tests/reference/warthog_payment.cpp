// Offline test adapter for the pinned upstream Core PaymentCreateMessage.
// This program accepts only public signed transaction data; it never sends RPCs.
#include "communication/create_payment.hpp"
#include "general/hex.hpp"
#include "general/reader.hpp"
#include "nlohmann/json.hpp"
#include <iostream>

int main()
{
    try {
        nlohmann::json input;
        std::cin >> input;
        std::array<uint8_t, PaymentCreateMessage::bytesize> bytes;
        std::array<uint8_t, 32> pin;
        if (!parse_hex(input.at("wire").get<std::string>(), bytes)
            || !parse_hex(input.at("pinHash").get<std::string>(), pin))
            throw std::runtime_error("invalid public test input");
        Reader reader(bytes);
        PaymentCreateMessage message(ReaderCheck<PaymentCreateMessage::bytesize> { reader });
        Hash hash(pin);
        Address sender(input.at("sender").get<std::string>());
        bool valid = reader.eof() && message.valid_signature(hash, sender);
        std::cout << nlohmann::json {
            { "valid", valid },
            { "digest", serialize_hex(message.tx_hash(hash)) }
        }.dump() << '\n';
    } catch (...) {
        std::cout << "{\"valid\":false}\n";
    }
}
