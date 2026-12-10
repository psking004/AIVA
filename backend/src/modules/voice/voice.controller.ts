/**
 * Voice Controller — POST /voice/speak returns natural cloud TTS audio (audio/wav).
 * Same DeviceAuthGuard as /ai/chat.
 */

import { Body, Controller, HttpCode, Post, Res, UseGuards } from '@nestjs/common';
import { Response } from 'express';
import { IsOptional, IsString, MaxLength } from 'class-validator';
import { DeviceAuthGuard } from '../auth/guards/device-auth.guard';
import { TtsError, VoiceService } from './voice.service';

export class SpeakRequestDto {
  @IsString()
  @MaxLength(5000)
  text!: string;

  @IsOptional()
  @IsString()
  @MaxLength(200)
  style?: string;
}

@Controller('voice')
@UseGuards(DeviceAuthGuard)
export class VoiceController {
  constructor(private readonly voiceService: VoiceService) {}

  @Post('speak')
  @HttpCode(200)
  async speak(@Body() body: SpeakRequestDto, @Res() res: Response): Promise<void> {
    try {
      const result = await this.voiceService.speak(body.text, body.style);
      res.setHeader('Content-Type', result.mimeType);
      res.setHeader('Content-Length', String(result.audio.length));
      res.setHeader('Cache-Control', 'no-store');
      res.setHeader('X-AIVA-TTS-Cache', result.cached ? 'hit' : 'miss');
      res.status(200).end(result.audio);
    } catch (err: unknown) {
      if (err instanceof TtsError) {
        res.status(err.status).json({ statusCode: err.status, code: err.code, message: err.message });
        return;
      }
      res.status(500).json({ statusCode: 500, code: 'TTS_INTERNAL', message: 'Cloud voice failed.' });
    }
  }
}
